"""Ошибки управления версиями плана."""


class PlanVersionNotFoundError(LookupError):
    def __init__(self, plan_version_id: int) -> None:
        super().__init__(f"версия плана {plan_version_id} не найдена")
        self.plan_version_id = plan_version_id


class PlanVersionNotReadyError(RuntimeError):
    """У версии нет применённых данных плана за её год: активировать нечего."""

    def __init__(self, plan_version_id: int, code: str) -> None:
        super().__init__(
            f"версию плана {code} нельзя активировать: нет применённых данных плана за её год"
        )
        self.plan_version_id = plan_version_id
        self.code = code
