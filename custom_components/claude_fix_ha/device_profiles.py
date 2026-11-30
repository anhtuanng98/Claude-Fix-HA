"""Device profiles: remember how a device was set up (by serial number) and restore it after a reset.

Saved per device: name, area, labels, and per entity: entity_id, name, icon, "show as" (device_class),
area, hidden/disabled, aliases, labels, entity options (units, voice-assistant exposure), and
switch_as_x helpers ("Show as light/fan/…").  When the same serial number shows up again with new
entities (device was reset and re-paired), the profile is applied to the new device, automations /
scripts / scenes that referenced the old device or entity registry ids are rewritten, and everything
is reloaded – so dashboards, automations and Matter bridges (e.g. Home Assistant Matter Hub, which
filters by entity_id / label / area) keep working as before.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import re
import shutil
import time
from typing import Any, Callable

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.components import persistent_notification
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

STORAGE_KEY = f"{DOMAIN}.device_profiles"
CHECK_DELAY = 60  # s after the last registry change of a device before we act
SNAPSHOT_DELAY = 30
YAML_FILES = ("automations.yaml", "scripts.yaml", "scenes.yaml")
HELPER_DOMAINS = ("switch_as_x",)
NOTIFICATION_ID = f"{DOMAIN}_device_restore"


def _key(manufacturer: str | None, serial: str) -> str:
    return f"{(manufacturer or '').strip().lower()}|{serial.strip().lower()}"


def _common_prefix(values: list[str]) -> str:
    if len(values) < 2:
        return ""
    return os.path.commonprefix(values)


def _enum_value(v: Any) -> str | None:
    return None if v is None else str(getattr(v, "value", v))


def all_devices(dev_reg: dr.DeviceRegistry) -> list[dr.DeviceEntry]:
    """All device entries; new HA iterates entries, older HA iterates ids of a mapping."""
    items = list(dev_reg.devices)
    if items and isinstance(items[0], str):
        return list(dev_reg.devices.values())
    return items


def _entry_ids(device: dr.DeviceEntry) -> list[str]:
    """Config entry ids of a device (new HA: single id, older HA: a set)."""
    single = getattr(device, "config_entry_id", None)
    if single:
        return [single]
    return list(getattr(device, "config_entries", None) or [])


class DeviceProfileManager:
    """Saves and restores device profiles."""

    def __init__(
        self,
        hass: HomeAssistant,
        domains: list[str],
        auto_restore: bool,
        ai_matcher: Callable[[list[dict], list[dict]], Any] | None = None,
    ) -> None:
        self.hass = hass
        self.domains = [d for d in domains if d]
        self.auto_restore = auto_restore
        self.ai_matcher = ai_matcher
        self._store: Store[dict[str, Any]] = Store(hass, 1, STORAGE_KEY)
        self.profiles: dict[str, dict[str, Any]] = {}
        self._timers: dict[str, Callable[[], None]] = {}
        self._snapshot_timer: Callable[[], None] | None = None
        self._busy: set[str] = set()
        self._unsubs: list[Callable[[], None]] = []
        self.last_results: list[dict[str, Any]] = []

    # ---------------------------------------------------------------- lifecycle
    async def async_setup(self) -> None:
        data = await self._store.async_load() or {}
        self.profiles = data.get("profiles", {})
        self._unsubs.append(
            self.hass.bus.async_listen(dr.EVENT_DEVICE_REGISTRY_UPDATED, self._on_device_event)
        )
        self._unsubs.append(
            self.hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, self._on_entity_event)
        )
        self._schedule_snapshot()

    @callback
    def async_unload(self) -> None:
        for unsub in self._unsubs:
            unsub()
        for cancel in self._timers.values():
            cancel()
        if self._snapshot_timer:
            self._snapshot_timer()
        self._unsubs.clear()
        self._timers.clear()

    async def _async_save(self) -> None:
        await self._store.async_save({"profiles": self.profiles})
        export = Path(self.hass.config.path(DOMAIN, "device_profiles.json"))

        def _write() -> None:
            export.parent.mkdir(parents=True, exist_ok=True)
            export.write_text(json.dumps(self.profiles, ensure_ascii=False, indent=2), encoding="utf-8")

        await self.hass.async_add_executor_job(_write)

    # ------------------------------------------------------------------ events
    @callback
    def _on_device_event(self, event: Event) -> None:
        if event.data.get("action") in ("create", "update"):
            self._schedule_check(event.data["device_id"])
        self._schedule_snapshot()

    @callback
    def _on_entity_event(self, event: Event) -> None:
        ent = er.async_get(self.hass).async_get(event.data.get("entity_id", ""))
        if ent and ent.device_id:
            self._schedule_check(ent.device_id)
        self._schedule_snapshot()

    @callback
    def _schedule_check(self, device_id: str) -> None:
        if cancel := self._timers.pop(device_id, None):
            cancel()

        async def _run(_now: Any) -> None:
            self._timers.pop(device_id, None)
            await self.async_check_device(device_id)

        self._timers[device_id] = async_call_later(self.hass, CHECK_DELAY, _run)

    @callback
    def _schedule_snapshot(self) -> None:
        if self._snapshot_timer:
            self._snapshot_timer()

        async def _run(_now: Any) -> None:
            self._snapshot_timer = None
            await self.async_snapshot_all()

        self._snapshot_timer = async_call_later(self.hass, SNAPSHOT_DELAY, _run)

    # ---------------------------------------------------------------- snapshot
    def _device_domains(self, device: dr.DeviceEntry) -> list[str]:
        out = []
        for entry_id in _entry_ids(device):
            if entry := self.hass.config_entries.async_get_entry(entry_id):
                out.append(entry.domain)
        return out

    def _eligible(self, device: dr.DeviceEntry) -> bool:
        if not device.serial_number:
            return False
        if not self.domains:
            return True
        return any(d in self.domains for d in self._device_domains(device))

    def _loaded(self, device: dr.DeviceEntry) -> bool:
        entries = [self.hass.config_entries.async_get_entry(e) for e in _entry_ids(device)]
        return bool(entries) and all(e and e.state is ConfigEntryState.LOADED for e in entries)

    def build_profile(self, device: dr.DeviceEntry) -> dict[str, Any]:
        ent_reg = er.async_get(self.hass)
        entities = [
            e
            for e in er.async_entries_for_device(ent_reg, device.id, include_disabled_entities=True)
            if e.platform not in HELPER_DOMAINS
        ]
        prefix = _common_prefix([e.unique_id for e in entities])
        ent_list = []
        for e in entities:
            ent_list.append(
                {
                    "id": e.id,
                    "entity_id": e.entity_id,
                    "domain": e.domain,
                    "platform": e.platform,
                    "unique_id": e.unique_id,
                    "tail": e.unique_id[len(prefix) :] if prefix else "",
                    "translation_key": e.translation_key,
                    "original_name": e.original_name,
                    "original_device_class": e.original_device_class,
                    "name": e.name,
                    "icon": e.icon,
                    "device_class": e.device_class,
                    "area_id": e.area_id,
                    "hidden_by": _enum_value(e.hidden_by),
                    "disabled_by": _enum_value(e.disabled_by),
                    "aliases": [a for a in e.aliases if isinstance(a, str)],
                    "labels": sorted(e.labels),
                    "options": {
                        k: dict(v) for k, v in (e.options or {}).items() if not k.endswith(".private")
                    },
                }
            )
        ids = {e["id"] for e in ent_list}
        helpers = []
        for entry in self.hass.config_entries.async_entries("switch_as_x"):
            source = entry.options.get("entity_id")
            resolved = er.async_resolve_entity_id(ent_reg, source) if source else None
            src = ent_reg.async_get(resolved) if resolved else None
            if not src or src.id not in ids:
                continue
            wrapper = er.async_entries_for_config_entry(ent_reg, entry.entry_id)
            w = wrapper[0] if wrapper else None
            helpers.append(
                {
                    "type": "switch_as_x",
                    "entry_id": entry.entry_id,
                    "source_id": src.id,
                    "target_domain": entry.options.get("target_domain"),
                    "invert": entry.options.get("invert", False),
                    "wrapper": None
                    if w is None
                    else {
                        "entity_id": w.entity_id,
                        "name": w.name,
                        "icon": w.icon,
                        "area_id": w.area_id,
                        "hidden_by": _enum_value(w.hidden_by),
                        "aliases": [a for a in w.aliases if isinstance(a, str)],
                        "labels": sorted(w.labels),
                        "options": {k: dict(v) for k, v in (w.options or {}).items() if not k.endswith(".private")},
                    },
                }
            )
        return {
            "serial": device.serial_number,
            "manufacturer": device.manufacturer,
            "model": device.model,
            "integrations": self._device_domains(device),
            "device_id": device.id,
            "name": device.name,
            "name_by_user": device.name_by_user,
            "area_id": device.area_id,
            "labels": sorted(device.labels),
            "entities": ent_list,
            "helpers": helpers,
            "saved_at": dt_util.now().isoformat(),
        }

    def _needs_restore(self, device: dr.DeviceEntry, profile: dict[str, Any]) -> bool:
        """New device for this serial, or same device but all its entities are new."""
        if not profile.get("entities"):
            return False
        ent_reg = er.async_get(self.hass)
        current = {
            e.id for e in er.async_entries_for_device(ent_reg, device.id, include_disabled_entities=True)
        }
        if not current:
            return False
        return not (current & {e["id"] for e in profile["entities"]})

    async def async_snapshot_all(self) -> int:
        dev_reg = dr.async_get(self.hass)
        count = 0
        changed = False
        for device in all_devices(dev_reg):
            if not self._eligible(device) or device.id in self._busy or not self._loaded(device):
                continue
            key = _key(device.manufacturer, device.serial_number)
            old = self.profiles.get(key)
            if old and self._needs_restore(device, old):
                continue  # keep the old profile until it was restored
            new = self.build_profile(device)
            count += 1
            if not old or {k: v for k, v in old.items() if k != "saved_at"} != {
                k: v for k, v in new.items() if k != "saved_at"
            }:
                self.profiles[key] = new
                changed = True
        if changed:
            await self._async_save()
        return count

    async def async_check_device(self, device_id: str) -> None:
        device = dr.async_get(self.hass).async_get(device_id)
        if not device or not self._eligible(device) or device_id in self._busy:
            return
        profile = self.profiles.get(_key(device.manufacturer, device.serial_number))
        if not profile or not self._needs_restore(device, profile):
            return
        if not self.auto_restore:
            persistent_notification.async_create(
                self.hass,
                f"Thiết bị **{device.name_by_user or device.name}** (S/N `{device.serial_number}`) vừa được "
                f"ghép lại. Gọi dịch vụ `claude_fix_ha.restore_device_profile` với thiết bị này để khôi phục "
                f"tên, entity ID, hiển thị dưới dạng và automation như trước.",
                title="Claude Assistant – Có hồ sơ thiết bị cũ",
                notification_id=f"{NOTIFICATION_ID}_{device_id}",
            )
            return
        await self.async_restore(device_id)

    # ----------------------------------------------------------------- restore
    def _match(
        self, old: list[dict[str, Any]], new: list[er.RegistryEntry]
    ) -> tuple[list[tuple[dict, er.RegistryEntry]], list[dict], list[er.RegistryEntry]]:
        prefix = _common_prefix([e.unique_id for e in new])
        tails = {e.id: (e.unique_id[len(prefix) :] if prefix else "") for e in new}
        pairs: list[tuple[dict, er.RegistryEntry]] = []
        rest_old = list(old)
        rest_new = list(new)

        def take(keyfn_old, keyfn_new) -> None:
            for o in list(rest_old):
                ko = keyfn_old(o)
                if ko is None:
                    continue
                cands = [n for n in rest_new if keyfn_new(n) == ko]
                if len(cands) == 1:
                    pairs.append((o, cands[0]))
                    rest_old.remove(o)
                    rest_new.remove(cands[0])

        take(lambda o: (o["domain"], o["tail"]) if o["tail"] else None, lambda n: (n.domain, tails[n.id]))
        take(
            lambda o: (o["domain"], o["translation_key"], o["original_device_class"], o["original_name"]),
            lambda n: (n.domain, n.translation_key, n.original_device_class, n.original_name),
        )
        take(lambda o: (o["domain"], o["original_name"]), lambda n: (n.domain, n.original_name))
        # finally: only one entity of that domain left on both sides
        for o in list(rest_old):
            same_o = [x for x in rest_old if x["domain"] == o["domain"]]
            same_n = [n for n in rest_new if n.domain == o["domain"]]
            if len(same_o) == 1 and len(same_n) == 1:
                pairs.append((o, same_n[0]))
                rest_old.remove(o)
                rest_new.remove(same_n[0])
        return pairs, rest_old, rest_new

    def _free_entity_id(self, entity_id: str, keep_id: str, report: list[str]) -> bool:
        """Make *entity_id* available (remove stale entries / restored states)."""
        ent_reg = er.async_get(self.hass)
        occupant = ent_reg.async_get(entity_id)
        if occupant and occupant.id != keep_id:
            dev = dr.async_get(self.hass).async_get(occupant.device_id) if occupant.device_id else None
            entry = (
                self.hass.config_entries.async_get_entry(occupant.config_entry_id)
                if occupant.config_entry_id
                else None
            )
            stale = entry is None or entry.state is not ConfigEntryState.LOADED or (
                occupant.device_id and dev is None
            )
            state = self.hass.states.get(entity_id)
            if not stale and state is not None and state.state != "unavailable":
                report.append(f"⚠️ `{entity_id}` đang được thiết bị khác dùng – bỏ qua")
                return False
            ent_reg.async_remove(entity_id)
            report.append(f"Đã xoá entity cũ `{entity_id}` để lấy lại ID")
        state = self.hass.states.get(entity_id)
        if state is not None and (state.attributes.get("restored") or occupant):
            self.hass.states.async_remove(entity_id)
        return True

    def _apply_entity(
        self, new: er.RegistryEntry, old: dict[str, Any], report: list[str]
    ) -> er.RegistryEntry:
        ent_reg = er.async_get(self.hass)
        kwargs: dict[str, Any] = {
            "name": old.get("name"),
            "icon": old.get("icon"),
            "area_id": old.get("area_id"),
            "aliases": set(old.get("aliases") or []),
            "labels": set(old.get("labels") or []),
            "hidden_by": er.RegistryEntryHider(old["hidden_by"]) if old.get("hidden_by") else None,
        }
        if "device_class" in old:
            kwargs["device_class"] = old.get("device_class")
        if old.get("disabled_by") in (None, "user"):
            kwargs["disabled_by"] = er.RegistryEntryDisabler.USER if old.get("disabled_by") else None
        if old["entity_id"] != new.entity_id and self._free_entity_id(old["entity_id"], new.id, report):
            kwargs["new_entity_id"] = old["entity_id"]
        try:
            updated = ent_reg.async_update_entity(new.entity_id, **kwargs)
        except ValueError as err:
            kwargs.pop("new_entity_id", None)
            updated = ent_reg.async_update_entity(new.entity_id, **kwargs)
            report.append(f"⚠️ Không đổi được `{new.entity_id}` → `{old['entity_id']}`: {err}")
        for domain, opts in (old.get("options") or {}).items():
            try:
                ent_reg.async_update_entity_options(updated.entity_id, domain, opts)
            except Exception as err:  # noqa: BLE001
                report.append(f"⚠️ Tuỳ chọn {domain} của `{updated.entity_id}`: {err}")
        return updated

    async def _restore_helpers(
        self, profile: dict[str, Any], id_map: dict[str, str], report: list[str]
    ) -> None:
        ent_reg = er.async_get(self.hass)
        for helper in profile.get("helpers", []):
            if helper.get("type") != "switch_as_x" or helper["source_id"] not in id_map:
                continue
            new_source_id = id_map[helper["source_id"]]
            source_entity_id = er.async_resolve_entity_id(ent_reg, new_source_id)
            existing = self.hass.config_entries.async_get_entry(helper["entry_id"])
            if existing:
                self.hass.config_entries.async_update_entry(
                    existing, options={**existing.options, "entity_id": new_source_id}
                )
                await self.hass.config_entries.async_reload(existing.entry_id)
                report.append(f"Đã nối lại 'Hiển thị dưới dạng {helper['target_domain']}' cho `{source_entity_id}`")
                continue
            try:
                flow = await self.hass.config_entries.flow.async_init(
                    "switch_as_x", context={"source": "user"}
                )
                result = await self.hass.config_entries.flow.async_configure(
                    flow["flow_id"],
                    {
                        "entity_id": source_entity_id,
                        "invert": bool(helper.get("invert")),
                        "target_domain": helper["target_domain"],
                    },
                )
            except Exception as err:  # noqa: BLE001
                report.append(f"⚠️ Không tạo lại được 'Hiển thị dưới dạng' cho `{source_entity_id}`: {err}")
                continue
            entry = result.get("result")
            await self.hass.async_block_till_done()
            wrapper_old = helper.get("wrapper")
            wrappers = er.async_entries_for_config_entry(ent_reg, entry.entry_id) if entry else []
            if wrapper_old and wrappers:
                self._apply_entity(wrappers[0], {**wrapper_old, "domain": wrappers[0].domain}, report)
            report.append(
                f"Đã tạo lại 'Hiển thị dưới dạng {helper['target_domain']}' cho `{source_entity_id}`"
                + (f" → `{wrapper_old['entity_id']}`" if wrapper_old else "")
            )

    async def _rewrite_yaml(self, id_map: dict[str, str], report: list[str]) -> list[str]:
        """Replace old device / entity registry ids in automations, scripts and scenes."""
        mapping = {o: n for o, n in id_map.items() if o and n and o != n}
        if not mapping:
            return []
        pattern = re.compile("|".join(re.escape(k) for k in sorted(mapping, key=len, reverse=True)))
        config_dir = Path(self.hass.config.config_dir)
        backup_dir = config_dir / DOMAIN / "backups"

        def _do() -> list[str]:
            changed = []
            for name in YAML_FILES:
                path = config_dir / name
                if not path.is_file():
                    continue
                text = path.read_text(encoding="utf-8")
                new_text, n = pattern.subn(lambda m: mapping[m.group(0)], text)
                if n:
                    backup_dir.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(path, backup_dir / f"{time.strftime('%Y%m%d-%H%M%S')}_{name}")
                    path.write_text(new_text, encoding="utf-8")
                    changed.append(f"{name} ({n})")
            return changed

        changed = await self.hass.async_add_executor_job(_do)
        for domain in ("automation", "script", "scene"):
            if changed and self.hass.services.has_service(domain, "reload"):
                await self.hass.services.async_call(domain, "reload", {}, blocking=True)
        if changed:
            report.append("Đã cập nhật ID thiết bị/entity trong: " + ", ".join(changed))
        return changed

    async def async_restore(self, device_id: str, serial: str | None = None) -> dict[str, Any]:
        dev_reg = dr.async_get(self.hass)
        ent_reg = er.async_get(self.hass)
        device = dev_reg.async_get(device_id)
        if device is None:
            return {"status": "error", "error": "unknown device"}
        key = _key(device.manufacturer, serial or device.serial_number or "")
        profile = self.profiles.get(key)
        if profile is None and serial:
            profile = next((p for p in self.profiles.values() if p["serial"].lower() == serial.lower()), None)
        if profile is None:
            return {"status": "error", "error": f"no saved profile for serial {serial or device.serial_number}"}

        self._busy.add(device_id)
        report: list[str] = []
        try:
            new_entities = [
                e
                for e in er.async_entries_for_device(ent_reg, device.id, include_disabled_entities=True)
                if e.platform not in HELPER_DOMAINS
            ]
            pairs, rest_old, rest_new = self._match(profile["entities"], new_entities)
            if rest_old and rest_new and self.ai_matcher:
                try:
                    extra = await self.ai_matcher(rest_old, [self._entity_brief(n) for n in rest_new])
                    for oi, ni in extra:
                        if 0 <= oi < len(rest_old) and 0 <= ni < len(rest_new):
                            pairs.append((rest_old[oi], rest_new[ni]))
                    matched_old = {id(p[0]) for p in pairs}
                    matched_new = {p[1].id for p in pairs}
                    rest_old = [o for o in rest_old if id(o) not in matched_old]
                    rest_new = [n for n in rest_new if n.id not in matched_new]
                    report.append(f"Claude ghép thêm {len(extra)} entity khó nhận diện")
                except Exception as err:  # noqa: BLE001
                    report.append(f"⚠️ Claude không ghép được entity: {err}")

            dev_reg.async_update_device(
                device.id,
                name_by_user=profile.get("name_by_user"),
                area_id=profile.get("area_id"),
                labels=set(profile.get("labels") or []),
            )
            report.append(
                f"Thiết bị: tên `{profile.get('name_by_user') or profile.get('name')}`, khu vực `{profile.get('area_id')}`"
            )

            id_map: dict[str, str] = {}
            if profile.get("device_id") and profile["device_id"] != device.id:
                id_map[profile["device_id"]] = device.id
            # rename in two passes so swapped ids do not collide
            for old, new in pairs:
                updated = self._apply_entity(new, old, report)
                id_map[old["id"]] = updated.id
                report.append(f"`{new.entity_id}` → `{updated.entity_id}`")
            for o in rest_old:
                report.append(f"⚠️ Không tìm thấy entity mới tương ứng với `{o['entity_id']}`")
            for n in rest_new:
                report.append(f"ℹ️ Entity mới không có trong hồ sơ: `{n.entity_id}`")

            await self._restore_helpers(profile, id_map, report)
            await self._rewrite_yaml(id_map, report)
        finally:
            self._busy.discard(device_id)

        await self.hass.async_block_till_done()
        refreshed = dev_reg.async_get(device_id)
        if refreshed:
            self.profiles[key] = self.build_profile(refreshed)
            await self._async_save()
        result = {
            "status": "ok",
            "device": profile.get("name_by_user") or profile.get("name"),
            "serial": profile["serial"],
            "restored": len(pairs),
            "unmatched_old": [o["entity_id"] for o in rest_old],
            "new_entities": [n.entity_id for n in rest_new],
            "report": report,
            "time": dt_util.now().isoformat(),
        }
        self.last_results = (self.last_results + [result])[-10:]
        persistent_notification.async_create(
            self.hass,
            "\n".join(f"- {line}" for line in report),
            title=f"Claude Assistant – Đã khôi phục {result['device']} (S/N {profile['serial']})",
            notification_id=f"{NOTIFICATION_ID}_{device_id}",
        )
        _LOGGER.info("Restored profile for %s: %s", result["device"], report)
        return result

    @staticmethod
    def _entity_brief(e: er.RegistryEntry) -> dict[str, Any]:
        return {
            "entity_id": e.entity_id,
            "domain": e.domain,
            "unique_id": e.unique_id,
            "translation_key": e.translation_key,
            "original_name": e.original_name,
            "original_device_class": e.original_device_class,
        }

    async def async_delete(self, serial: str) -> int:
        keys = [k for k, p in self.profiles.items() if p["serial"].lower() == serial.lower()]
        for k in keys:
            del self.profiles[k]
        if keys:
            await self._async_save()
        return len(keys)

    def summary(self) -> list[dict[str, Any]]:
        return [
            {
                "serial": p["serial"],
                "manufacturer": p.get("manufacturer"),
                "model": p.get("model"),
                "name": p.get("name_by_user") or p.get("name"),
                "integrations": p.get("integrations"),
                "entities": [e["entity_id"] for e in p.get("entities", [])],
                "helpers": [f"{h['target_domain']}:{(h.get('wrapper') or {}).get('entity_id')}" for h in p.get("helpers", [])],
                "saved_at": p.get("saved_at"),
            }
            for p in self.profiles.values()
        ]
