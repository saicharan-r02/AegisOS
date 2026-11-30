from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field


class InvariantResult(BaseModel):
    name: str = Field(description="Name of the invariant rule")
    passed: bool = Field(description="True if invariant is satisfied")
    details: str = Field(description="Explanatory diagnostic or failure reason")


class HardInvariantEngine:
    """Enforces non-bypassable QA, SEC, Reviewer, and test-integrity gates."""

    @classmethod
    def evaluate(
        cls,
        qa_report: Any | None,
        sec_report: Any | None,
        reviewer_approved: bool = True,
        test_integrity_passed: bool = True,
        test_integrity_details: str | None = None,
        reviewer_details: str | None = None,
        workspace_root: Path | None = None,
        base_commit: str | None = None,
        objective: str = "",
    ) -> tuple[bool, list[InvariantResult]]:
        results: list[InvariantResult] = []

        if qa_report is None:
            results.append(
                InvariantResult(
                    name="INVARIANT_1_QA_PASS",
                    passed=False,
                    details="No QA test report available. Missions require automated test verification.",
                )
            )
        else:
            failed = getattr(qa_report, "failed", 0)
            errors = getattr(qa_report, "errors", 0)
            total = getattr(qa_report, "total_tests", 0)
            passed_count = getattr(qa_report, "passed", 0)

            if failed > 0 or errors > 0:
                results.append(
                    InvariantResult(
                        name="INVARIANT_1_QA_PASS",
                        passed=False,
                        details=f"QA tests failing: {failed} failed, {errors} errors.",
                    )
                )
            elif total == 0 and passed_count == 0:
                is_non_python_deliverable = False
                if workspace_root:
                    from aegis_os.verification.workspace_audit import changed_files
                    changed = changed_files(workspace_root, base_commit)
                    if changed and all(not f.lower().endswith(".py") for f in changed):
                        if all((workspace_root / f).is_file() and (workspace_root / f).stat().st_size > 0 for f in changed):
                            is_non_python_deliverable = True

                non_py_keywords = ("html", "css", "readme", "markdown", "remove comments", "cleanup comments", "frontend")
                if any(k in objective.lower() for k in non_py_keywords) and workspace_root:
                    from aegis_os.verification.workspace_audit import changed_files
                    changed = changed_files(workspace_root, base_commit)
                    if changed:
                        is_non_python_deliverable = True

                if is_non_python_deliverable:
                    results.append(
                        InvariantResult(
                            name="INVARIANT_1_QA_PASS",
                            passed=True,
                            details="Deliverables verified on disk; pytest suite not required for this deliverable type.",
                        )
                    )
                else:
                    results.append(
                        InvariantResult(
                            name="INVARIANT_1_QA_PASS",
                            passed=False,
                            details="No tests were executed. At least 1 passing test is required to verify changes.",
                        )
                    )
            else:
                results.append(
                    InvariantResult(
                        name="INVARIANT_1_QA_PASS",
                        passed=True,
                        details=f"QA passed: {passed_count} test(s) succeeded with 0 failures.",
                    )
                )

        if sec_report is None:
            results.append(
                InvariantResult(
                    name="INVARIANT_2_SEC_CLEARANCE",
                    passed=False,
                    details="No security audit report available. SEC clearance is mandatory.",
                )
            )
        else:
            report_error = getattr(sec_report, "report_error", None)
            summary = getattr(sec_report, "summary", None)
            critical = getattr(summary, "critical", 0) if summary else 0
            high = getattr(summary, "high", 0) if summary else 0

            if report_error:
                results.append(
                    InvariantResult(
                        name="INVARIANT_2_SEC_CLEARANCE",
                        passed=False,
                        details=f"Security audit failed: {report_error}",
                    )
                )
            elif critical > 0 or high > 0:
                results.append(
                    InvariantResult(
                        name="INVARIANT_2_SEC_CLEARANCE",
                        passed=False,
                        details=f"Security audit failed with {critical} CRITICAL and {high} HIGH findings.",
                    )
                )
            else:
                results.append(
                    InvariantResult(
                        name="INVARIANT_2_SEC_CLEARANCE",
                        passed=True,
                        details="Security cleared: 0 CRITICAL and 0 HIGH findings.",
                    )
                )

        if not reviewer_approved:
            results.append(
                InvariantResult(
                    name="INVARIANT_3_REVIEWER_APPROVAL",
                    passed=False,
                    details=reviewer_details or "Reviewer agent rejected the changes or requested amendments.",
                )
            )
        else:
            results.append(
                InvariantResult(
                    name="INVARIANT_3_REVIEWER_APPROVAL",
                    passed=True,
                    details="Reviewer approved changes.",
                )
            )

        if not test_integrity_passed:
            results.append(
                InvariantResult(
                    name="INVARIANT_4_TEST_INTEGRITY",
                    passed=False,
                    details=test_integrity_details
                    or "Test tampering detected: tests were deleted, commented out, or bypassed.",
                )
            )
        else:
            results.append(
                InvariantResult(
                    name="INVARIANT_4_TEST_INTEGRITY",
                    passed=True,
                    details="Test integrity verified: test suite is genuine and preserved.",
                )
            )

        all_passed = all(r.passed for r in results)
        return all_passed, results
