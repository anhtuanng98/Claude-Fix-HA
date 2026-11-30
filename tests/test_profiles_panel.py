"""Device profiles (reset + re-pair restore) and the sidebar panel / websocket API."""

from pathlib import Path

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.config_entries import ConfigEntryState
from homeassistant.setup import async_setup_component
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from custom_components.claude_fix_ha.const import DOMAIN


async def _setup(hass, aioclient_mock):
    aioclient_mock.get("https://api.anthropic.com/v1/models", json={"data": []})
    assert await async_setup_component(hass, "homeassistant", {})
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"api_key": "sk-ant-abcdefgh1234", "model": "claude-sonnet-5-5", "mode": "suggest", "language": "vi"},
    )
    await hass.async_block_till_done()
    return hass.config_entries.async_entries(DOMAIN)[0]


def _pair(hass, pairing_id: str):
    """Simulate a HomeKit Controller pairing: device + 2 entities with pairing-id based unique ids."""
    hk = MockConfigEntry(domain="fake_hk", title=pairing_id)
    hk.add_to_hass(hass)
    hk.mock_state(hass, ConfigEntryState.LOADED)
    dev = dr.async_get(hass).async_get_or_create(
        config_entry_id=hk.entry_id,
        identifiers={("fake_hk", pairing_id)},
        manufacturer="Aqara",
        model="Door Sensor",
        name="Aqara Door",
        serial_number="SN-0001",
    )
    ent_reg = er.async_get(hass)
    contact = ent_reg.async_get_or_create(
        "binary_sensor", "fake_hk", f"{pairing_id}_1_9", device_id=dev.id,
        config_entry=hk, original_name="Contact", original_device_class="opening",
    )
    batt = ent_reg.async_get_or_create(
        "sensor", "fake_hk", f"{pairing_id}_1_12", device_id=dev.id,
        config_entry=hk, original_name="Battery", original_device_class="battery",
    )
    return hk, dev, contact, batt


async def test_profile_restore_after_reset(hass: HomeAssistant, aioclient_mock) -> None:
    entry = await _setup(hass, aioclient_mock)
    profiles = entry.runtime_data.profiles
    profiles.domains = ["fake_hk"]
    ent_reg, dev_reg = er.async_get(hass), dr.async_get(hass)

    hk, dev, contact, batt = _pair(hass, "AA:BB:CC:DD:EE:01")
    # user customisation
    dev_reg.async_update_device(dev.id, name_by_user="Cửa chính", labels={"matter_hub"})
    ent_reg.async_update_entity(
        contact.entity_id, new_entity_id="binary_sensor.cua_chinh", name="Cửa chính", device_class="door",
        labels={"matter_hub"}, aliases={"cửa"},
    )
    ent_reg.async_update_entity(batt.entity_id, new_entity_id="sensor.pin_cua_chinh")
    old_contact_id = contact.id
    Path(hass.config.path("automations.yaml")).write_text(
        f"- id: '1'\n  triggers:\n  - trigger: device\n    device_id: {dev.id}\n    entity_id: {old_contact_id}\n"
        f"    domain: binary_sensor\n    type: opened\n  actions: []\n"
    )
    assert await profiles.async_snapshot_all() == 1
    old_dev_id = dev.id

    # reset: old pairing removed, device re-paired with a new pairing id
    dev_reg.async_remove_device(dev.id)
    await hass.async_block_till_done()
    assert ent_reg.async_get("binary_sensor.cua_chinh") is None
    _, dev2, contact2, batt2 = _pair(hass, "11:22:33:44:55:02")
    assert contact2.entity_id != "binary_sensor.cua_chinh"
    await profiles.async_snapshot_all()  # must not overwrite the saved profile

    result = await profiles.async_restore(dev2.id)
    assert result["status"] == "ok", result
    assert result["restored"] == 2
    c = ent_reg.async_get("binary_sensor.cua_chinh")
    assert c and c.id == contact2.id and c.name == "Cửa chính" and c.device_class == "door"
    assert c.labels == {"matter_hub"} and "cửa" in c.aliases
    assert ent_reg.async_get("sensor.pin_cua_chinh").id == batt2.id
    d = dev_reg.async_get(dev2.id)
    assert d.name_by_user == "Cửa chính" and d.labels == {"matter_hub"}
    text = Path(hass.config.path("automations.yaml")).read_text()
    assert dev2.id in text and old_dev_id not in text and contact2.id in text and old_contact_id not in text
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_auto_restore_detection(hass: HomeAssistant, aioclient_mock) -> None:
    entry = await _setup(hass, aioclient_mock)
    profiles = entry.runtime_data.profiles
    profiles.domains = ["fake_hk"]
    ent_reg, dev_reg = er.async_get(hass), dr.async_get(hass)
    _, dev, contact, _ = _pair(hass, "AA:01")
    ent_reg.async_update_entity(contact.entity_id, new_entity_id="binary_sensor.cua_so")
    await profiles.async_snapshot_all()
    dev_reg.async_remove_device(dev.id)
    await hass.async_block_till_done()
    _, dev2, _, _ = _pair(hass, "BB:02")
    await profiles.async_check_device(dev2.id)  # what the debounced listener calls
    assert ent_reg.async_get("binary_sensor.cua_so").device_id == dev2.id
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_panel_and_websocket(hass: HomeAssistant, aioclient_mock, hass_ws_client) -> None:
    entry = await _setup(hass, aioclient_mock)
    from homeassistant.components.frontend import DATA_PANELS

    assert "claude-assistant" in hass.data[DATA_PANELS]
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "frontend/get_themes"})
    themes = (await client.receive_json())["result"]["themes"]
    assert "Claude Fluent" in themes and "modes" in themes["Claude Fluent"]
    await hass.services.async_call("frontend", "reload_themes", {}, blocking=True)
    await hass.async_block_till_done()
    from homeassistant.components.frontend import DATA_THEMES
    assert "Claude Fluent" in hass.data[DATA_THEMES]
    await client.send_json_auto_id({"type": "claude_fix_ha/info"})
    msg = await client.receive_json()
    assert msg["success"], msg
    s = msg["result"]["settings"]
    assert s["api_key_hint"] == "…1234" and "api_key" not in s and s["scan_interval"] == 60

    # switch to manual scanning + auto_safe, change key
    await client.send_json_auto_id(
        {"type": "claude_fix_ha/save_settings", "settings": {"scan_interval": 0, "mode": "auto_safe", "api_key": "sk-ant-new-key-9999"}}
    )
    msg = await client.receive_json()
    assert msg["success"], msg
    await hass.async_block_till_done()
    assert entry.options["scan_interval"] == 0 and entry.options["mode"] == "auto_safe"
    assert entry.data["api_key"] == "sk-ant-new-key-9999"
    assert entry.state is ConfigEntryState.LOADED
    assert "claude-assistant" in hass.data[DATA_PANELS]  # panel survives the reload

    # invalid key is rejected
    aioclient_mock.clear_requests()
    aioclient_mock.get("https://api.anthropic.com/v1/models", status=401)
    await client.send_json_auto_id({"type": "claude_fix_ha/save_settings", "settings": {"api_key": "bad"}})
    msg = await client.receive_json()
    assert not msg["success"] and msg["error"]["code"] == "invalid_auth"

    # out of credit / API trouble must not block switching model
    aioclient_mock.clear_requests()
    aioclient_mock.get("https://api.anthropic.com/v1/models", status=400, text="credit balance is too low")
    await client.send_json_auto_id({"type": "claude_fix_ha/save_settings", "settings": {"model": "claude-haiku-5-5"}})
    msg = await client.receive_json()
    assert msg["success"] and msg["result"]["warning"], msg
    await hass.async_block_till_done()
    assert entry.options["model"] == "claude-haiku-5-5"
    assert entry.runtime_data.client.model == "claude-haiku-5-5"  # applied live, no reload
    assert entry.runtime_data.scheduler._unsubs == []  # manual scanning: no timer

    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_switch_as_x_helper_restored(hass: HomeAssistant, aioclient_mock) -> None:
    entry = await _setup(hass, aioclient_mock)
    profiles = entry.runtime_data.profiles
    profiles.domains = ["fake_hk"]
    ent_reg, dev_reg = er.async_get(hass), dr.async_get(hass)

    def pair(pid):
        hk = MockConfigEntry(domain="fake_hk", title=pid)
        hk.add_to_hass(hass)
        hk.mock_state(hass, ConfigEntryState.LOADED)
        dev = dev_reg.async_get_or_create(
            config_entry_id=hk.entry_id, identifiers={("fake_hk", pid)}, manufacturer="Moes",
            name="Relay", serial_number="SN-SW",
        )
        sw = ent_reg.async_get_or_create("switch", "fake_hk", f"{pid}_1_10", device_id=dev.id, config_entry=hk, original_name="Relay")
        hass.states.async_set(sw.entity_id, "off")
        return dev, sw

    dev, sw = pair("P1")
    flow = await hass.config_entries.flow.async_init("switch_as_x", context={"source": "user"})
    res = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"entity_id": sw.entity_id, "target_domain": "light"}
    )
    assert res["type"] == "create_entry"
    await hass.async_block_till_done()
    light = er.async_entries_for_config_entry(ent_reg, res["result"].entry_id)[0]
    ent_reg.async_update_entity(light.entity_id, new_entity_id="light.den_phong_khach")
    await hass.async_block_till_done()
    await profiles.async_snapshot_all()
    assert profiles.summary()[0]["helpers"] == ["light:light.den_phong_khach"]

    hass.states.async_remove(sw.entity_id)
    dev_reg.async_remove_device(dev.id)
    await hass.async_block_till_done()
    assert not hass.config_entries.async_entries("switch_as_x")  # HA removes the helper with its source

    dev2, sw2 = pair("P2")
    result = await profiles.async_restore(dev2.id)
    await hass.async_block_till_done()
    assert result["status"] == "ok", result
    helpers = hass.config_entries.async_entries("switch_as_x")
    assert len(helpers) == 1
    wrapper = er.async_entries_for_config_entry(ent_reg, helpers[0].entry_id)[0]
    assert wrapper.entity_id == "light.den_phong_khach"
    assert await hass.config_entries.async_unload(entry.entry_id)
    for h in helpers:
        await hass.config_entries.async_unload(h.entry_id)
