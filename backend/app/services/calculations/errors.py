"""Ошибки слоя расчётов, которые нельзя честно показать как бизнес-состояние.

`NO_DATA`, `OPEN`, отсутствующий план, неподтверждённый остаток и недоступные лимиты —
нормальные состояния и ошибками не являются. Сюда относится только то, что делает расчёт
невозможным или недостоверным: неизвестный год и нарушенные инварианты БД.

Сообщения исключений техничны и предназначены для логов; наружу HTTP API отдаёт только
машинный код и нейтральный текст (D52).
"""


class CalculationError(Exception):
    """Базовая ошибка слоя расчётов."""


class YearNotAvailableError(CalculationError):
    """Год не настроен в календаре системы (`dim_period`)."""

    def __init__(self, year: int) -> None:
        super().__init__(f"год {year} отсутствует в dim_period")
        self.year = year


class DataStateInconsistentError(CalculationError):
    """Состояние БД нарушает инварианты импорта и не может быть представлено как NULL."""


class DimensionNotAvailableError(CalculationError):
    """Фильтр указывает на несуществующее измерение справочника.

    Пустая выборка по существующему коду — нормальное состояние и отдаётся как данные;
    сюда относится только неизвестный код или несовместимая пара «группа + категория».
    """

    def __init__(self, dimension: str, code: str, *, reason: str | None = None) -> None:
        super().__init__(reason or f"{dimension} «{code}» отсутствует в справочнике")
        self.dimension = dimension
        self.code = code


class LimitArticleNotFoundError(CalculationError):
    """Статьи лимита с таким кодом нет в справочнике (или она неактивна и не загружена)."""

    def __init__(self, code: str) -> None:
        super().__init__(f"статья лимита «{code}» отсутствует")
        self.code = code


class GgeGroupNotFoundError(CalculationError):
    """Группы ГГЭ с таким кодом нет в справочнике (или она неактивна и не загружена)."""

    def __init__(self, code: str) -> None:
        super().__init__(f"группа ГГЭ «{code}» отсутствует")
        self.code = code
