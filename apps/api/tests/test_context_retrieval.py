from pathlib import Path

from app.agents.context import build_repo_context, repository_context_budget


def test_repository_context_ranks_task_relevant_files_and_adds_line_numbers(tmp_path):
    relevant = tmp_path / "src" / "payments"
    relevant.mkdir(parents=True)
    unrelated = tmp_path / "src" / "analytics"
    unrelated.mkdir(parents=True)

    (relevant / "refund_service.py").write_text(
        "def process_refund(payment_id):\n"
        "    validate_payment(payment_id)\n"
        "    return issue_refund(payment_id)\n",
        encoding="utf-8",
    )
    (unrelated / "dashboard.py").write_text(
        "def render_dashboard():\n"
        "    return build_chart()\n",
        encoding="utf-8",
    )

    result = build_repo_context(str(tmp_path), "repair payment refund validation", 1_000)

    assert "src/payments/refund_service.py" in result
    assert "validate_payment" in result
    assert "    2:" in result
    assert "src/analytics/dashboard.py (relevance=" not in result
    assert "not an exhaustive snapshot" in result


def test_repository_context_respects_token_budget_and_skips_dependency_folders(tmp_path):
    source = tmp_path / "src"
    source.mkdir()
    (source / "important.py").write_text(
        "\n".join(f"def payment_refund_handler_{i}(): return {i}" for i in range(200)),
        encoding="utf-8",
    )
    dependency = tmp_path / "node_modules" / "fake"
    dependency.mkdir(parents=True)
    (dependency / "payment_refund.py").write_text("SECRET_DEPENDENCY_MARKER", encoding="utf-8")
    (source / "private_key_config.py").write_text("PRIVATE_KEY_MARKER", encoding="utf-8")

    result = build_repo_context(str(tmp_path), "payment refund handler", 350)

    assert len(result) <= 350 * 4
    assert "important.py" in result
    assert "SECRET_DEPENDENCY_MARKER" not in result
    assert "PRIVATE_KEY_MARKER" not in result
    assert "node_modules" not in result
    private_query = build_repo_context(str(tmp_path), "private key", 350)
    assert "PRIVATE_KEY_MARKER" not in private_query


def test_repository_budget_scales_and_reserves_space_for_fixed_context():
    small = repository_context_budget(8_192, "task " * 100, "project guidance " * 100)
    large = repository_context_budget(128_000, "task", "guidance")
    constrained = repository_context_budget(8_192, "task " * 10_000, "")

    assert small > 0
    assert small < large
    assert constrained == 0


def test_missing_or_outside_workspace_returns_empty_context(tmp_path):
    assert build_repo_context("", "payment refund", 500) == ""
    assert build_repo_context(str(tmp_path / "missing"), "payment refund", 500) == ""


def test_python_symbol_retrieval_surfaces_matching_definitions_and_imports(tmp_path):
    source = tmp_path / "services"
    source.mkdir()
    (source / "billing.py").write_text(
        "from app.payments.gateway import RefundGateway\n"
        "\n"
        "class PaymentRefundService:\n"
        "    def issue_refund(self, payment_id):\n"
        "        gateway = RefundGateway()\n"
        "        return gateway.refund(payment_id)\n"
        "\n"
        "def unrelated_report():\n"
        "    return 'report'\n",
        encoding="utf-8",
    )
    result = build_repo_context(str(tmp_path), "inspect payment refund service", 1_000)
    assert "MATCHING SYMBOLS" in result
    assert "class PaymentRefundService" in result
    assert "function issue_refund" in result
    assert "lines 3-" in result
    assert "RefundGateway" in result


def test_typescript_symbol_retrieval_surfaces_exports_and_line_references(tmp_path):
    source = tmp_path / "src"
    source.mkdir()
    (source / "refunds.ts").write_text(
        "import { PaymentClient } from './payment-client';\n"
        "\n"
        "export class RefundService {\n"
        "  constructor(private client: PaymentClient) {}\n"
        "  async issueRefund(paymentId: string) {\n"
        "    return this.client.refund(paymentId);\n"
        "  }\n"
        "}\n"
        "\n"
        "export const validateRefund = (paymentId: string) => Boolean(paymentId);\n",
        encoding="utf-8",
    )
    result = build_repo_context(str(tmp_path), "payment refund service validation", 1_000)
    assert "class RefundService" in result
    assert "function validateRefund" in result
    assert "import PaymentClient" in result
    assert "lines 3-" in result



def test_python_cross_file_relationships_include_import_and_unmatched_caller(tmp_path):
    package = tmp_path / "billing"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "refunds.py").write_text(
        "def issue_refund(payment_id):\n    return payment_id\n",
        encoding="utf-8",
    )
    (package / "api.py").write_text(
        "from billing.refunds import issue_refund\n"
        "\ndef handle_request(payload):\n"
        "    return issue_refund(payload)\n",
        encoding="utf-8",
    )
    result = build_repo_context(str(tmp_path), "payment refund", 1_000)
    assert "CROSS-FILE SYMBOL RELATIONSHIPS" in result
    assert "IMPORT: billing/api.py:L1 imports issue_refund from billing/refunds.py" in result
    assert "CALL SITE: billing/api.py:L4 -> billing/refunds.py:issue_refund" in result


def test_typescript_cross_file_relationships_resolve_relative_import_and_call(tmp_path):
    source = tmp_path / "src"
    source.mkdir()
    (source / "refund-service.ts").write_text(
        "export function issueRefund(paymentId: string) { return paymentId; }\n",
        encoding="utf-8",
    )
    (source / "controller.ts").write_text(
        "import { issueRefund } from './refund-service';\n"
        "\nexport function handle(payload: string) {\n"
        "  return issueRefund(payload);\n"
        "}\n",
        encoding="utf-8",
    )
    result = build_repo_context(str(tmp_path), "payment refund", 1_000)
    assert "IMPORT: src/controller.ts:L1 imports issueRefund from src/refund-service.ts" in result
    assert "CALL SITE: src/controller.ts:L4 -> src/refund-service.ts:issueRefund" in result


def test_change_impact_identifies_python_callers_dependencies_and_tests(tmp_path):
    package = tmp_path / "billing"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "gateway.py").write_text(
        "class PaymentGateway:\n    pass\n",
        encoding="utf-8",
    )
    (package / "refunds.py").write_text(
        "from billing.gateway import PaymentGateway\n"
        "\ndef issue_refund(payment_id):\n"
        "    return payment_id\n",
        encoding="utf-8",
    )
    (package / "api.py").write_text(
        "from billing.refunds import issue_refund\n"
        "\ndef handle_request(payload):\n"
        "    return issue_refund(payload)\n",
        encoding="utf-8",
    )
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_refunds.py").write_text(
        "from billing.refunds import issue_refund\n"
        "\ndef test_issue_refund():\n"
        "    assert issue_refund('p-1') == 'p-1'\n",
        encoding="utf-8",
    )

    result = build_repo_context(str(tmp_path), "payment refund", 1_200)
    assert "CHANGE IMPACT" in result
    assert "TARGET: billing/refunds.py:L3 issue_refund" in result
    assert "DEPENDS ON: billing/refunds.py:L1 imports PaymentGateway from billing/gateway.py" in result
    assert "CALLER: billing/api.py:L4 -> billing/refunds.py:issue_refund" in result
    assert "TEST IMPORT: tests/test_refunds.py:L1 -> billing/refunds.py:issue_refund" in result
    assert "TEST CALL: tests/test_refunds.py:L4 -> billing/refunds.py:issue_refund" in result
    assert "AFFECTED TEST FILES: tests/test_refunds.py" in result


def test_change_impact_identifies_typescript_importers_and_test_files(tmp_path):
    source = tmp_path / "src"
    source.mkdir()
    (source / "refund-service.ts").write_text(
        "export function issueRefund(paymentId: string) { return paymentId; }\n",
        encoding="utf-8",
    )
    (source / "controller.ts").write_text(
        "import { issueRefund } from './refund-service';\n"
        "\nexport function handle(payload: string) {\n"
        "  return issueRefund(payload);\n"
        "}\n",
        encoding="utf-8",
    )
    (source / "refund-service.test.ts").write_text(
        "import { issueRefund } from './refund-service';\n"
        "test('refund', () => { expect(issueRefund('p-1')).toBe('p-1'); });\n",
        encoding="utf-8",
    )

    result = build_repo_context(str(tmp_path), "payment refund", 1_200)
    assert "TARGET: src/refund-service.ts:L1 issueRefund" in result
    assert "CALLER: src/controller.ts:L4 -> src/refund-service.ts:issueRefund" in result
    assert "TEST IMPORT: src/refund-service.test.ts:L1 -> src/refund-service.ts:issueRefund" in result
    assert "TEST CALL: src/refund-service.test.ts:L2 -> src/refund-service.ts:issueRefund" in result


def test_change_impact_ranks_auth_api_as_critical_and_flags_missing_tests(tmp_path):
    api = tmp_path / "apps" / "api" / "app" / "api"
    api.mkdir(parents=True)
    (api / "auth_routes.py").write_text(
        "from apps.api.app.security import verify_token\n"
        "\ndef authenticate_user(token):\n"
        "    return verify_token(token)\n",
        encoding="utf-8",
    )
    security = tmp_path / "apps" / "api" / "app"
    (security / "security.py").write_text(
        "def verify_token(token):\n    return bool(token)\n",
        encoding="utf-8",
    )
    worker = tmp_path / "apps" / "api" / "app" / "worker.py"
    worker.write_text(
        "from apps.api.app.api.auth_routes import authenticate_user\n"
        "\ndef handle(token):\n    return authenticate_user(token)\n",
        encoding="utf-8",
    )

    result = build_repo_context(str(tmp_path), "authenticate user", 1_500)
    assert "RISK: CRITICAL" in result
    assert "auth/security" in result or "API boundary" in result
    assert "BLAST RADIUS:" in result
    assert "VALIDATION GAP: no direct tests detected" in result
    assert "PRIORITY TESTS: locate or add focused unit and integration tests" in result
    assert "REVIEW BEFORE EDIT:" in result
    assert "heuristic static estimate, not a probability" in result


def test_change_impact_scores_multiple_production_callers_as_high(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "pricing.py").write_text(
        "def calculate_price(amount):\n    return amount\n",
        encoding="utf-8",
    )
    for name in ("checkout.py", "cart.py", "invoice.py"):
        (src / name).write_text(
            "from src.pricing import calculate_price\n"
            "\ndef run(amount):\n    return calculate_price(amount)\n",
            encoding="utf-8",
        )
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_pricing.py").write_text(
        "from src.pricing import calculate_price\n",
        encoding="utf-8",
    )

    result = build_repo_context(str(tmp_path), "calculate price", 1_500)
    assert "RISK: HIGH" in result
    assert "3 direct production callsites" in result
    assert "VALIDATION: 1 directly linked test file(s) found" in result
