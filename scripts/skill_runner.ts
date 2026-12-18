import fs from "node:fs";
import path from "node:path";

export interface SkillInputSpec {
  field: string;
  detail: string;
}

export interface WorkflowStepSpec {
  stepTitle: string;
  actions: string[];
}

export interface SkillSpecification {
  id: string;
  slug: string;
  title: string;
  description: string;
  category: string;
  language: string;
  inputsRequired: SkillInputSpec[];
  workflowSteps: WorkflowStepSpec[];
  rules: string[];
  pitfalls: string[];
  checklist: string[];
}

export interface ValidationSummary {
  slug: string;
  ready: boolean;
  readinessPercent: number;
  presentFields: string[];
  missingFields: string[];
}

export const SKILL_SPEC: SkillSpecification = {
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
};

export function createInputTemplate(): Record<string, string> {
  const template: Record<string, string> = {};
  for (const item of SKILL_SPEC.inputsRequired) {
    template[item.field] = "";
  }
  return template;
}

export function validateSkillInput(payload: Record<string, unknown>): ValidationSummary {
  const presentFields: string[] = [];
  const missingFields: string[] = [];
  for (const item of SKILL_SPEC.inputsRequired) {
    const raw = payload[item.field];
    const hasValue = raw !== undefined && raw !== null && String(raw).trim().length > 0;
    if (hasValue) presentFields.push(item.field);
    else missingFields.push(item.field);
  }
  const total = SKILL_SPEC.inputsRequired.length;
  const readinessPercent = total > 0 ? Math.round((presentFields.length / total) * 1000) / 10 : 100;
  return { slug: SKILL_SPEC.slug, ready: missingFields.length === 0, readinessPercent, presentFields, missingFields };
}

function runCli(): void {
  const args = process.argv.slice(2);
  if (args.includes("--checklist")) {
    console.log(SKILL_SPEC.checklist.map((item, idx) => `${idx + 1}. [ ] ${item}`).join("\n"));
    return;
  }
  const tplIdx = args.indexOf("--template");
  if (tplIdx !== -1 && args[tplIdx + 1]) {
    const outPath = path.resolve(args[tplIdx + 1]);
    fs.writeFileSync(outPath, JSON.stringify(createInputTemplate(), null, 2) + "\n", "utf8");
    console.log("Wrote template:", outPath);
    return;
  }
  const valIdx = args.indexOf("--validate");
  if (valIdx !== -1 && args[valIdx + 1]) {
    const parsed = JSON.parse(fs.readFileSync(path.resolve(args[valIdx + 1]), "utf8")) as Record<string, unknown>;
    const result = validateSkillInput(parsed);
    console.log(JSON.stringify(result, null, 2));
    if (!result.ready) process.exitCode = 2;
    return;
  }
  console.log(JSON.stringify({
    id: SKILL_SPEC.id,
    slug: SKILL_SPEC.slug,
    title: SKILL_SPEC.title,
    category: SKILL_SPEC.category,
    inputs: SKILL_SPEC.inputsRequired.map((x) => x.field),
  }, null, 2));
}

if (process.argv[1] && process.argv[1].endsWith("skill_runner.ts")) {
  runCli();
}
