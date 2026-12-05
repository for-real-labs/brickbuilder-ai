from decimal import Decimal

import pytest

from experiments.pip_routing.compare import route_totals
from fable_agent.pip_routing import ASTRA, SOL, PipRouting
from fable_agent.provider import Budget, BudgetExhausted


def test_escalated_call_reserves_astra_tokens_from_the_same_budget():
    budget = Budget("0.10", SOL)
    assert budget.output_allowance(5000, 10000, carried_context=False) > 2048
    with pytest.raises(BudgetExhausted):
        budget.output_allowance(5000, 10000, carried_context=False, model=ASTRA)
    assert budget.remaining == Decimal("0.10") and budget.model == SOL


def test_repairs_on_unrelated_joints_do_not_trigger_escalation():
    route = PipRouting("finish", None)
    a = ("floating", "roof", (0, 0, 0))
    b = ("floating", "roof", (80, 0, 0))
    route.record_patch(a, a, "left post", None)
    route.record_patch(b, b, "right post", None)
    assert route.failed_patches == 1 and not route.escalated
    route.record_patch(b, None, "", None)
    assert route.failed_patches == 0


def test_failed_attempts_and_retries_are_included_in_cost_per_verified_edit():
    def row(case, route, status, cost):
        return dict(case=case, route=route, status=status, cost_usd=cost)
    totals = route_totals([row("A", "handoff", "failed", ".75"), row("A", "handoff", "published", "1.00"),
                          row("B", "handoff", "failed", ".50"), row("A", "finish", "failed", "1.25")])
    assert totals["handoff"] == dict(attempts=3, verified_edits=1, total_usd="2.25", usd_per_verified_edit="2.25")
    assert totals["finish"]["usd_per_verified_edit"] is None
