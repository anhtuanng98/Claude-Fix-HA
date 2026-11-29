# Claude Fix HA

[![hacs](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://hacs.xyz)
[![Validate](https://github.com/anhtuanng98/Claude-fix-ha/actions/workflows/validate.yml/badge.svg)](https://github.com/anhtuanng98/Claude-fix-ha/actions/workflows/validate.yml)

Integration cho Home Assistant dùng **Claude API** để đọc toàn bộ log lỗi của hệ thống, tìm nguyên nhân gốc và **tự sửa** hoặc **hướng dẫn cách sửa** từng bước (tiếng Việt hoặc tiếng Anh).

## Đọc được những gì

| Nguồn | Chi tiết |
|---|---|
| Home Assistant Core & integration | Mọi `WARNING`/`ERROR` kèm traceback (gộp lỗi trùng, đếm số lần), gồm cả lỗi đã có trước khi integration khởi động (từ `system_log`) |
| Integration không tải được | Config entry ở trạng thái `setup_error`, `setup_retry`, `migration_error`… kèm lý do |
| Repairs | Các mục trong **Cài đặt › Sửa chữa** |
| Supervisor | Resolution center (issues, suggestions, unhealthy/unsupported) + log Supervisor |
| Add-on | Log của mọi add-on đang chạy hoặc đang lỗi (lọc dòng lỗi) |
| Host OS | Log hệ điều hành (tuỳ chọn, mặc định tắt) |

> Add-on / Supervisor / Host chỉ có trên **Home Assistant OS** hoặc **Supervised**. Bản Container/Core vẫn đọc được log core, integration và repairs.

Khi cần, Claude tự điều tra thêm bằng công cụ chỉ-đọc: đọc file YAML trong `/config`, xem traceback đầy đủ, log/thông tin add-on, trạng thái entity, config entry. `secrets.yaml`, `.storage`, database, chứng chỉ… **không bao giờ** được đọc.

## 3 chế độ sửa lỗi

| Chế độ | Claude được làm gì |
|---|---|
| **Chỉ gợi ý** (mặc định) | Phân tích + hướng dẫn từng bước, không thay đổi gì |
| **Tự sửa an toàn** | Reload integration lỗi, reload YAML (automation, script, template…), restart/start add-on, áp dụng gợi ý sửa của Supervisor |
| **Tự sửa toàn quyền** | Thêm: sửa file `.yaml` trong `/config` (tự backup vào `/config/claude_fix_ha/backups/`, kiểm tra cấu hình, **tự hoàn tác** nếu cấu hình lỗi) và restart Home Assistant khi cần |

Claude không bao giờ gỡ cài đặt, xoá hay hạ cấp thứ gì.

## Cài đặt

1. HACS › menu ⋮ › **Custom repositories** › thêm `https://github.com/anhtuanng98/Claude-fix-ha`, loại **Integration**.
2. Tìm **Claude Fix HA** › Download › khởi động lại Home Assistant.
3. **Cài đặt › Thiết bị & dịch vụ › Thêm integration › Claude Fix HA**.
4. Nhập Claude API key (tạo tại <https://console.anthropic.com/settings/keys>), chọn model, chế độ, ngôn ngữ.

Yêu cầu Home Assistant 2024.12 trở lên.

## Sử dụng

- **Nút** `button.claude_fix_ha_analyze_now` (Phân tích ngay).
- **Quét tự động** theo chu kỳ (mặc định 60 phút; 0 = tắt). Claude **chỉ được gọi khi có lỗi mới** so với lần trước, nên hệ thống ổn thì không tốn token. Lần quét đầu chạy 5 phút sau khi HA khởi động xong.
- **Kết quả** hiện ở thông báo (chuông) của Home Assistant và trong sensor `sensor.claude_fix_ha_last_analysis` (thuộc tính `summary`, `issues`, `actions`, `usage`).
- `sensor.claude_fix_ha_current_errors`: số lỗi đang tồn tại (cập nhật mỗi phút, không tốn token).

### Dịch vụ

```yaml
# Phân tích ngay, có thể hỏi thêm và ghi đè chế độ cho lần chạy này
action: claude_fix_ha.analyze
data:
  question: "Vì sao Zigbee hay bị mất kết nối buổi tối?"
  mode: suggest            # suggest | auto_safe | auto_full
  include_warnings: true
response_variable: report
```

```yaml
# Quên các lỗi đã phân tích để lần sau phân tích lại từ đầu
action: claude_fix_ha.clear_history
```

### Gửi báo cáo về điện thoại

```yaml
automation:
  - alias: "Claude Fix HA – báo lỗi về điện thoại"
    triggers:
      - trigger: event
        event_type: claude_fix_ha_report
    conditions:
      - condition: template
        value_template: "{{ trigger.event.data.issue_count > 0 }}"
    actions:
      - action: notify.mobile_app_dien_thoai
        data:
          title: "Home Assistant có {{ trigger.event.data.issue_count }} lỗi"
          message: "{{ trigger.event.data.summary }}"
```

## Tuỳ chọn (Cấu hình integration)

| Tuỳ chọn | Mặc định |
|---|---|
| Model Claude | `claude-sonnet-5-5` (có `claude-opus-5-5`, `claude-haiku-5-5`, hoặc nhập model khác) |
| Chế độ sửa lỗi | Chỉ gợi ý |
| Ngôn ngữ báo cáo | Tiếng Việt |
| Chu kỳ quét (phút) | 60 |
| Phân tích cả warning | Tắt |
| Đọc log add-on / host | Bật / Tắt |
| Ẩn mật khẩu, token, email trước khi gửi | Bật |
| Hiện thông báo | Bật |
| Số bước điều tra tối đa | 12 |

## Scrypted + HomeKit (camera Imou / Dahua)

Nếu add-on **Scrypted** được cài, integration đọc log Scrypted sâu hơn (1500 dòng, gồm console của plugin HomeKit, Rebroadcast…) và tự nhận diện lỗi như:

```
Front Yard video codec must be h264 but is h265. This stream may fail.
```

Claude được nạp sẵn kiến thức tối ưu HomeKit: H.264 cho cả luồng chính và luồng phụ, tắt smart codec (H.264+/H.265+), FPS 15–20, **keyframe 4 giây (GOP = 4 × FPS)**, VBR, bật Rebroadcast/prebuffer, Accessory mode, Snapshot plugin…

**Cho Claude chỉnh camera hộ bạn:** vào *Cấu hình* integration, ô **Camera Imou / Dahua**, mỗi camera một dòng:

```
Front Yard | 192.168.1.50 | admin | MAANTOAN
```

- Tên đặt **giống tên camera trong Scrypted**.
- Với Imou: user `admin`, mật khẩu là **mã an toàn (safety code)** in trên tem camera (hoặc mật khẩu thiết bị đặt trong app Imou Life).
- Ở chế độ *Chỉ gợi ý*, Claude chỉ **đọc** cấu hình mã hoá của camera. Ở chế độ *Tự sửa an toàn* trở lên, Claude có thể **đổi** codec sang H.264, FPS, GOP, bitrate, profile và tắt smart codec qua API Dahua CGI.
- Một số đời Imou tắt API HTTP — khi đó Claude sẽ hướng dẫn chỉnh bằng app Imou Life hoặc Dahua ConfigTool.

RTSP của Imou: `rtsp://admin:<safety code>@<IP>:554/cam/realmonitor?channel=1&subtype=0` (luồng chính), `subtype=1` (luồng phụ).

## Bảo mật & chi phí

- Log được gửi tới `api.anthropic.com`. Mặc định mật khẩu, token, API key, JWT, email, thông tin đăng nhập trong URL đều được thay bằng `***` trước khi gửi; options của add-on luôn bị ẩn mật khẩu.
- Mỗi lần phân tích thường tốn vài nghìn đến vài chục nghìn token tuỳ số lỗi; số token dùng hiển thị ở cuối mỗi báo cáo và trong thuộc tính `usage`. Dùng `claude-haiku-5-5` để tiết kiệm.
- Chế độ **toàn quyền** có thể sửa file cấu hình của bạn – hãy chắc chắn bạn có bản sao lưu.

## Phát triển

```bash
pip install -r requirements_test.txt
pytest
```

## License

MIT
