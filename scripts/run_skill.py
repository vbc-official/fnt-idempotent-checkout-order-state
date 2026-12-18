#!/usr/bin/env python3
"""Python runner and input validator for fnt-idempotent-checkout-order-state."""

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

SKILL_SPEC: Dict[str, Any] = json.loads(r"""{
  "id": "416",
  "slug": "fnt-idempotent-checkout-order-state",
  "title": "Thiết kế máy trạng thái đơn hàng và chống tạo đơn trùng (Idempotency Key)",
  "description": "Thiết kế máy trạng thái đơn hàng (Order State Machine) chặt chẽ tránh chuyển trạng thái sai quy trình, kết hợp cơ chế Idempotency-Key từ client/API gateway để chống tạo đơn trùng và trừ tiền 2 lần khi người dùng bấm đúp hoặc mạng chập chờn.",
  "category": "Tích hợp Web/App & Fintech Việt Nam",
  "language": "vi",
  "nd30Compliant": false,
  "inputsRequired": [
    {
      "field": "Sơ đồ trạng thái đơn hàng (Order States)",
      "detail": "Danh sách đầy đủ trạng thái: DRAFT, PENDING_PAYMENT, PAID, CONFIRMED, PACKING, SHIPPING, DELIVERED, COMPLETED, CANCELLED, REFUNDED."
    },
    {
      "field": "Ma trận chuyển đổi hợp lệ",
      "detail": "Quy định rõ từ trạng thái A được phép chuyển sang các trạng thái B nào và bởi tác nhân nào (User, Admin, Webhook, Cron)."
    },
    {
      "field": "Cơ chế lưu Idempotency Key",
      "detail": "Redis hoặc bảng `idempotency_keys` lưu key, request_hash, trạng thái đang xử lý (LOCKED) và response đã lưu."
    },
    {
      "field": "Chính sách hoàn trả tài nguyên khi hủy",
      "detail": "Quy tắc nhả tồn kho (release stock), hoàn voucher và hoàn tiền ví khi đơn chuyển sang CANCELLED."
    }
  ],
  "workflowSteps": [
    {
      "stepTitle": "Định nghĩa Ma trận chuyển đổi trạng thái (Order FSM)",
      "actions": [
        "Liệt kê bảng chuyển đổi hợp lệ dạng Map<CurrentState, AllowedNextStates[]>; mọi yêu cầu chuyển trạng thái không nằm trong bảng phải bị từ chối với lỗi HTTP 409 Conflict.",
        "Tách riêng trạng thái thanh toán (payment_status) và trạng thái giao vận (fulfillment_status) hoặc định nghĩa rõ mối liên hệ giữa chúng."
      ]
    },
    {
      "stepTitle": "Triển khai Middleware Idempotency-Key cho API tạo đơn",
      "actions": [
        "Yêu cầu Frontend sinh UUID v4 cho mỗi phiên checkout và gửi qua header `Idempotency-Key`; nếu người dùng bấm lại khi mạng lỗi thì giữ nguyên key đó.",
        "Tại Backend, dùng `SET key 'PROCESSING' NX EX 30` (Redis) hoặc INSERT UNIQUE vào DB: nếu đang PROCESSING thì trả HTTP 409/429; nếu đã COMPLETED thì trả lại đúng response JSON cũ mà không tạo đơn mới."
      ]
    },
    {
      "stepTitle": "Kiểm tra Request Fingerprint tránh dùng nhầm Key",
      "actions": [
        "Tính hash SHA-256 của payload giỏ hàng/đặt đơn đi kèm `Idempotency-Key`.",
        "Nếu cùng một `Idempotency-Key` nhưng payload khác nhau (user sửa giỏ hàng nhưng client quên đổi key), trả về lỗi 422 Unprocessable Entity."
      ]
    },
    {
      "stepTitle": "Cập nhật trạng thái an toàn với Atomic Condition / Optimistic Lock",
      "actions": [
        "Mọi câu lệnh UPDATE trạng thái đơn hàng phải kèm điều kiện trạng thái cũ và tăng version: `UPDATE orders SET status = :next, version = version + 1 WHERE id = :id AND status = :expected_current AND version = :expected_version`.",
        "Nếu số dòng bị ảnh hưởng (affected rows) === 0, rollback transaction ngay lập tức để ngăn 2 luồng xung đột (ví dụ vừa hủy đơn vừa giao hàng)."
      ]
    },
    {
      "stepTitle": "Ghi lịch sử chuyển trạng thái và giải phóng tài nguyên",
      "actions": [
        "Mỗi lần chuyển trạng thái thành công, ghi 1 bản ghi vào `order_state_logs` (from_status, to_status, actor_type, actor_id, reason, created_at).",
        "Khi chuyển sang CANCELLED/EXPIRED, chạy logic hoàn tồn kho và hoàn lượt sử dụng voucher trong cùng transaction."
      ]
    }
  ],
  "rules": [
    "Idempotency Key TTL tối thiểu = 24 giờ để bao phủ các lần retry từ mobile app hoặc webhook.",
    "Quy tắc cập nhật trạng thái: `affected_rows === 1` mới được coi là chuyển trạng thái thành công; nếu 0 phải ném ConcurrentModificationError.",
    "Không bao giờ cho phép chuyển từ trạng thái kết thúc (COMPLETED, CANCELLED, REFUNDED) ngược về trạng thái đang xử lý."
  ],
  "pitfalls": [
    "Dùng debounce ở nút bấm Frontend làm giải pháp duy nhất; khi mạng chập chờn hoặc user mở 2 tab, backend vẫn bị tạo 2 đơn.",
    "Không lưu response cũ cho Idempotency-Key mà trả lỗi 409 khiến app client tưởng đặt hàng thất bại dù đơn đầu đã thành công.",
    "Kiểm tra trạng thái trong code (`if (order.status === 'PENDING')`) rồi mới UPDATE mà không có `WHERE status = 'PENDING'` hay `FOR UPDATE`, dẫn đến race condition."
  ],
  "checklist": [
    "Tài liệu và code OrderStateMachine với đầy đủ ma trận chuyển đổi hợp lệ.",
    "Idempotency Middleware (Redis/Postgres) kiểm tra key, request hash và cache response.",
    "Cập nhật DB theo cơ chế Optimistic Lock (`version`) + bảng `order_state_logs`.",
    "Integration test mô phỏng 2 luồng xung đột: khách bấm hủy đơn đồng thời với admin xác nhận đơn."
  ]
}""")


def build_template() -> Dict[str, str]:
    """Create starter JSON keyed by every required field."""
    return {item["field"]: "" for item in SKILL_SPEC["inputsRequired"]}


def validate_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Validate input JSON against required fields."""
    missing: List[str] = []
    present: List[str] = []
    for item in SKILL_SPEC["inputsRequired"]:
        field = item["field"]
        val = payload.get(field)
        if val is None or (isinstance(val, str) and not val.strip()):
            missing.append(field)
        else:
            present.append(field)
    total = len(SKILL_SPEC["inputsRequired"])
    score = round((len(present) / total) * 100, 1) if total else 100.0
    return {
        "skill": SKILL_SPEC["slug"],
        "ready": len(missing) == 0,
        "readinessPercent": score,
        "presentFields": present,
        "missingFields": missing,
    }


def render_runbook(payload: Dict[str, Any]) -> str:
    """Render structured Markdown runbook from supplied inputs."""
    lines = [
        f"# Runbook: [{SKILL_SPEC['id']}] {SKILL_SPEC['title']}",
        f"- Category: {SKILL_SPEC['category']}",
        "",
        "## Provided Inputs",
    ]
    for item in SKILL_SPEC["inputsRequired"]:
        field = item["field"]
        lines.append(f"- **{field}**: {payload.get(field, '<missing>')}")
    lines.append("")
    lines.append("## Workflow Steps")
    for idx, step in enumerate(SKILL_SPEC["workflowSteps"], start=1):
        lines.append(f"{idx}. **{step['stepTitle']}**")
        for act in step["actions"]:
            lines.append(f"   - {act}")
    lines.append("")
    lines.append("## Checklist")
    for chk in SKILL_SPEC["checklist"]:
        lines.append(f"- [ ] {chk}")
    return "\n".join(lines)


def export_markdown_report(payload: Dict[str, Any], out_path: Path) -> None:
    """Write a complete Markdown audit and checklist report to disk."""
    validation = validate_payload(payload)
    sections = [
        render_runbook(payload),
        "",
        "## Readiness Assessment",
        f"- Ready: {validation['ready']}",
        f"- Readiness Score: {validation['readinessPercent']}%",
        f"- Missing Fields: {', '.join(validation['missingFields']) or 'None'}",
        "",
        "## Key Rules & Guardrails",
    ]
    for rule in SKILL_SPEC["rules"]:
        sections.append(f"- {rule}")
    sections.append("")
    sections.append("## Common Pitfalls")
    for pitfall in SKILL_SPEC["pitfalls"]:
        sections.append(f"- {pitfall}")
    out_path.write_text("\n".join(sections) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=f"Runner for {SKILL_SPEC['slug']}")
    parser.add_argument("--info", action="store_true")
    parser.add_argument("--checklist", action="store_true")
    parser.add_argument("--template", metavar="FILE")
    parser.add_argument("--validate", metavar="FILE")
    parser.add_argument("--runbook", metavar="FILE")
    args = parser.parse_args()

    if args.template:
        out_path = Path(args.template)
        out_path.write_text(json.dumps(build_template(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"Wrote starter input template to {out_path}")
        return 0
    if args.validate:
        data = json.loads(Path(args.validate).read_text(encoding="utf-8"))
        report = validate_payload(data)
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0 if report["ready"] else 2
    if args.runbook:
        data = json.loads(Path(args.runbook).read_text(encoding="utf-8"))
        print(render_runbook(data))
        return 0
    if args.checklist:
        for idx, chk in enumerate(SKILL_SPEC["checklist"], start=1):
            print(f"{idx}. [ ] {chk}")
        return 0

    print(json.dumps({
        "id": SKILL_SPEC["id"],
        "slug": SKILL_SPEC["slug"],
        "title": SKILL_SPEC["title"],
        "category": SKILL_SPEC["category"],
        "requiredInputCount": len(SKILL_SPEC["inputsRequired"]),
        "workflowStepCount": len(SKILL_SPEC["workflowSteps"]),
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
