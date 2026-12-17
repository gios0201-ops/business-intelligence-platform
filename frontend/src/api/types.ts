// Modified for the Nova BI demo edition. See NOTICE.
/**
 * Контракт `GET /api/v1/dashboard` (docs/architecture/dashboard-api-v1.md, D48, D51).
 *
 * Деньги, проценты и средние приходят строками с двумя знаками после точки и остаются
 * строками: frontend их не пересчитывает и не превращает в `number` (D54).
 */

/** Десятичное значение строкой, например `"5615321000.00"` или `"-7.41"`. */
export type DecimalString = string;

/** Период `"YYYY-MM"`. */
export type PeriodString = string;

export type PeriodStatus = 'CLOSED' | 'OPEN' | 'NO_DATA';
export type DashboardMode = 'YTD' | 'MONTH' | 'QUARTER' | 'RANGE';
export type GroupKind = 'income' | 'expense';
export type PlanLevel = 'GROUP' | 'CATEGORY' | 'NONE';

export interface RequestedPeriodStatus {
  period: PeriodString;
  status: PeriodStatus;
}

/** Актуализирован ли выбранный период целиком (2.5H). */
export type ActualizationStatus = 'COMPLETE' | 'INCOMPLETE' | 'NONE';

/**
 * Дата актуализации выбранного периода (2.5H).
 *
 * `COMPLETE` — период актуализирован целиком, `effective_date` — самая старая из дат его
 * месяцев: до неё период актуален весь. `INCOMPLETE` — часть месяцев без даты, общей даты
 * нет, `missing_periods` называет эти месяцы. `NONE` — период ни разу не актуализировали.
 */
export interface Actualization {
  status: ActualizationStatus;
  /** Дата ISO `"2026-09-25"`; `null` вне состояния `COMPLETE`. */
  effective_date: string | null;
  missing_periods: PeriodString[];
}

export interface DashboardMeta {
  year: number;
  month: number | null;
  /** Квартал 1–4 режима `QUARTER`; `null` в остальных режимах. */
  quarter: number | null;
  /** Границы выбранного диапазона месяцев; заполнены только в режиме `RANGE` (2.5C). */
  period_from: PeriodString | null;
  period_to: PeriodString | null;
  mode: DashboardMode;
  requested_period: PeriodString | null;
  /** Месяцы выбранного режима: пусто для YTD, три месяца для квартала, выбранные для диапазона. */
  requested_periods: PeriodString[];
  /** Статус каждого запрошенного месяца: из чего сложился срез. */
  requested_period_statuses: RequestedPeriodStatus[];
  requested_period_status: PeriodStatus | null;
  preliminary: boolean;
  last_closed_period: PeriodString | null;
  fact_through_period: PeriodString | null;
  plan_version_code: string | null;
  opening_balance_confirmed: boolean | null;
  limits_available: boolean;
  limits_reason: string | null;
  actualization: Actualization;
}

/**
 * Почему процент к базе не рассчитан при известных значениях (D59): нулевая база, значение и
 * база разных знаков, нулевое значение при отрицательной базе. Это не отсутствие данных:
 * сумма в рублях есть, а процент был бы бессмысленным — интерфейс показывает «н/з».
 */
export type PctReason = 'ZERO_BASE' | 'SIGN_MISMATCH' | 'ZERO_VALUE';

export interface MetricValues {
  fact: DecimalString | null;
  plan: DecimalString | null;
  variance_amount: DecimalString | null;
  variance_pct: DecimalString | null;
  progress_pct: DecimalString | null;
  /** Причина отсутствия процентов отклонения и выполнения (D59); `null` — посчитаны или нет данных. */
  pct_reason: PctReason | null;
}

export interface FinanceGroup extends MetricValues {
  code: string;
  name: string;
  kind: GroupKind;
  /** Доля расходной группы в итоге расходов периода (D157); у доходной группы — `null`. */
  share_pct: DecimalString | null;
}

export interface FullYearPlanItem {
  code: string;
  name: string;
  kind: GroupKind;
  plan: DecimalString | null;
}

export interface FinanceSummary {
  groups: FinanceGroup[];
  totals: {
    income: MetricValues;
    expenses: MetricValues;
    net_cashflow: MetricValues;
  };
  full_year_plan: FullYearPlanItem[];
}

export interface PlanFactCategory extends MetricValues {
  code: string;
  name: string;
  sort_order: number;
}

export interface PlanFactGroup extends MetricValues {
  code: string;
  name: string;
  kind: GroupKind;
  plan_level: PlanLevel;
  categories: PlanFactCategory[];
}

export interface PlanFact {
  groups: PlanFactGroup[];
}

export interface CashflowPeriod {
  period: PeriodString;
  status: PeriodStatus;
  preliminary: boolean;
  opening_balance: DecimalString | null;
  income: DecimalString | null;
  expenses: DecimalString | null;
  net_cashflow: DecimalString | null;
  closing_balance: DecimalString | null;
}

export interface Cashflow {
  opening_balance: DecimalString | null;
  opening_balance_confirmed: boolean | null;
  closing_balance: DecimalString | null;
  periods: CashflowPeriod[];
}

export interface StructureItem {
  code: string;
  name: string;
  amount: DecimalString;
  share_pct: DecimalString | null;
}

export interface Structure {
  total: DecimalString | null;
  items: StructureItem[];
}

export interface Structures {
  expenses: Structure;
  income_categories: Structure;
  project_categories: Structure;
}

export interface TopExpenseItem {
  rank: number;
  group_code: string;
  group_name: string;
  category_code: string;
  category_name: string;
  amount: DecimalString;
  share_pct: DecimalString | null;
}

export interface TopExpenses {
  limit: number;
  total_expenses: DecimalString | null;
  excluded_zero: number;
  negative_included: number;
  items: TopExpenseItem[];
}

export interface DynamicsPeriod {
  period: PeriodString;
  status: PeriodStatus;
  preliminary: boolean;
  income_fact: DecimalString | null;
  expenses_fact: DecimalString | null;
  net_cashflow_fact: DecimalString | null;
  income_plan: DecimalString | null;
  expenses_plan: DecimalString | null;
  net_cashflow_plan: DecimalString | null;
  closing_balance_fact: DecimalString | null;
  /** Накопительный итог с начала года. Факт становится `null` с первого месяца без факта. */
  income_fact_cumulative: DecimalString | null;
  expenses_fact_cumulative: DecimalString | null;
  net_cashflow_fact_cumulative: DecimalString | null;
  income_plan_cumulative: DecimalString | null;
  expenses_plan_cumulative: DecimalString | null;
  net_cashflow_plan_cumulative: DecimalString | null;
}

export interface Dynamics {
  periods: DynamicsPeriod[];
}

export interface HeadcountAverage {
  code: string;
  average: DecimalString | null;
}

export interface HeadcountGroup {
  code: string;
  name: string;
  parent_code: string | null;
  plan: number | null;
  fact: number | null;
  variance_count: number | null;
  variance_pct: DecimalString | null;
}

export interface HeadcountPeriod {
  period: PeriodString;
  status: PeriodStatus;
  preliminary: boolean;
  groups: HeadcountGroup[];
}

export interface Headcount {
  /** Состояние периода по статусам численности, а не финансов. */
  requested_period_status: PeriodStatus | null;
  preliminary: boolean;
  last_closed_period: PeriodString | null;
  /** Среднее факта только по CLOSED-месяцам с фактом; не среднее выбранного месяца (D49). */
  average_closed_actual: HeadcountAverage[];
  average_periods: PeriodString[];
  periods: HeadcountPeriod[];
}

export interface Limits {
  available: boolean;
  reason: string | null;
  details: string | null;
}

// --- лимиты и ГГЭ (API фазы 2.3C, D118–D123) -------------------------------------------------

/** Статус статьи или группы ГГЭ; вычисляет только backend. */
export type LimitStatus = 'WITHIN_LIMIT' | 'EXCEEDED' | 'NO_DATA';

/** Почему у статьи статус «нет данных». */
export type LimitArticleReason =
  | 'NO_LIMITS_INPUT'
  | 'NOT_IN_LIMITS_INPUT'
  | 'NO_BUDGET'
  | 'ZERO_BUDGET'
  | 'NO_CONFIRMED_MAPPING'
  | 'NO_FACT_PERIODS'
  | 'NO_HISTORICAL_ACTUAL';

/** Почему у группы ГГЭ статус «нет данных». */
export type GgeReason = 'NO_LIMITS_INPUT' | 'NO_GGE_LIMIT' | 'EMPTY_GROUP' | 'MEMBER_NO_DATA';

export type LimitArticleFlag = 'HISTORICAL_DATE_MISSING' | 'HISTORICAL_DATE_NOT_MONTH_BOUNDARY';

/** Состояние данных лимитов года. Время загрузки файла бизнес-датой не является и не приходит. */
export interface LimitsMeta {
  year: number;
  /** Есть применённая загрузка входных значений лимитов этого года. */
  available: boolean;
  /** `NO_LIMITS_INPUT` — бизнес-состояние (ответ 200), а не ошибка. */
  reason: 'NO_LIMITS_INPUT' | null;
  limits_input_batch_id: number | null;
  limits_input_version_no: number | null;
  /**
   * Дата актуальности BI (2.5E): месяц, по который показан факт лимитов. `null` — ограничения
   * нет, показан год целиком. Это параметр представления, а не свойство загруженных данных.
   */
  as_of_period: PeriodString | null;
  /** Дата актуальности файла прежней версии шаблона; `null` — файл её не несёт. */
  limits_as_of_date: string | null;
  historical_actual_date: string | null;
  /** Последний месяц непрерывной цепочки закрытых месяцев. */
  official_actual_through: PeriodString | null;
  /** Последний месяц с фактом (открытый или закрытый). */
  preliminary_actual_through: PeriodString | null;
  official_periods: PeriodString[];
  preliminary_periods: PeriodString[];
  /**
   * На какую дату актуальны месяцы, чей факт показан (D155). Это не `as_of_period`: тот
   * говорит, какие месяцы смотрят, а это — когда их данные обновляли.
   */
  actualization: Actualization;
}

/**
 * Статья лимита. `official_*` — только непрерывная цепочка закрытых месяцев, `preliminary_*` —
 * закрытые и открытые месяцы; `null` — данных нет, а не ноль.
 */
export interface LimitArticle {
  code: string;
  name: string;
  section: LimitSection;
  sort_order: number;
  gge_group_code: string | null;
  in_limits_input: boolean;
  budget_rub: DecimalString | null;
  historical_actual_rub: DecimalString | null;
  historical_actual_date: string | null;
  note: string | null;
  flags: LimitArticleFlag[];
  official_current_actual_rub: DecimalString | null;
  official_accumulated_rub: DecimalString | null;
  official_remaining_rub: DecimalString | null;
  official_remaining_pct: DecimalString | null;
  official_utilization_pct: DecimalString | null;
  official_exceedance_pct: DecimalString | null;
  official_status: LimitStatus;
  official_status_reason: LimitArticleReason | null;
  official_warning: boolean | null;
  official_through_period: PeriodString | null;
  preliminary_current_actual_rub: DecimalString | null;
  preliminary_accumulated_rub: DecimalString | null;
  preliminary_remaining_rub: DecimalString | null;
  preliminary_remaining_pct: DecimalString | null;
  preliminary_utilization_pct: DecimalString | null;
  preliminary_exceedance_pct: DecimalString | null;
  preliminary_status: LimitStatus;
  preliminary_status_reason: LimitArticleReason | null;
  preliminary_warning: boolean | null;
  preliminary_through_period: PeriodString | null;
}

/** Группа ГГЭ: лимит — итоговый (уже с корректировкой); корректировка — только для показа. */
export interface GgeGroup {
  code: string;
  name: string;
  sort_order: number;
  members: string[];
  limit_rub: DecimalString | null;
  adjustment_rub: DecimalString | null;
  adjustment_note: string | null;
  official_current_actual_rub: DecimalString | null;
  official_accumulated_rub: DecimalString | null;
  official_remaining_rub: DecimalString | null;
  official_utilization_pct: DecimalString | null;
  official_exceedance_pct: DecimalString | null;
  official_status: LimitStatus;
  official_status_reason: GgeReason | null;
  official_missing_members: string[];
  preliminary_current_actual_rub: DecimalString | null;
  preliminary_accumulated_rub: DecimalString | null;
  preliminary_remaining_rub: DecimalString | null;
  preliminary_utilization_pct: DecimalString | null;
  preliminary_exceedance_pct: DecimalString | null;
  preliminary_status: LimitStatus;
  preliminary_status_reason: GgeReason | null;
  preliminary_missing_members: string[];
}

/** Ответ `GET /api/v1/limits`. Итога по всем статьям нет: сумма статей — не бюджет проекта. */
export interface LimitsReport {
  meta: LimitsMeta;
  articles: LimitArticle[];
  gge_groups: GgeGroup[];
}

export interface LimitMappingRule {
  category_code: string;
  category_name: string;
  share: string;
  site_code: string | null;
  valid_from: string;
  valid_to: string | null;
}

export interface LimitCategoryContribution {
  category_code: string;
  category_name: string;
  amount_rub: DecimalString;
}

export interface LimitMonth {
  period: PeriodString;
  status: PeriodStatus;
  in_window: boolean;
  in_official: boolean;
  in_preliminary: boolean;
  current_actual_rub: DecimalString | null;
  categories: LimitCategoryContribution[];
}

/** Ответ `GET /api/v1/limits/articles/{code}`. */
export interface LimitArticleDetail {
  meta: LimitsMeta;
  article: LimitArticle;
  mapping: LimitMappingRule[];
  months: LimitMonth[];
}

/** Ответ `GET /api/v1/limits/gge-groups/{code}`. */
export interface GgeGroupDetail {
  meta: LimitsMeta;
  group: GgeGroup;
  members: LimitArticle[];
}

// --- аналитика (Modern BI, этап 1) ---------------------------------------------------------

/** Направление изменения. Нейтрально: «больше / меньше», а не «лучше / хуже». */
export type Direction = 'UP' | 'DOWN' | 'FLAT';
export type StatementSeverity = 'INFO' | 'ATTENTION';
export type DriverLevel = 'GROUP' | 'CATEGORY';
export type DriverSetKind = 'VARIANCE' | 'COMPARISON';

/** Период расчёта вместе с его состоянием: месяц, квартал или «весь год». */
export interface PeriodRef {
  mode: DashboardMode;
  period: PeriodString | null;
  quarter: number | null;
  periods: PeriodString[];
  status: PeriodStatus | null;
  preliminary: boolean;
  has_fact: boolean;
}

/** Показатель сравнения периодов: факт с фактом, план сюда не входит. */
export interface ComparisonMetric {
  key: string;
  name: string;
  kind: GroupKind | null;
  current: DecimalString | null;
  previous: DecimalString | null;
  delta: DecimalString | null;
  delta_pct: DecimalString | null;
  direction: Direction | null;
  /** Причина отсутствия процента изменения (D59). */
  delta_pct_reason: PctReason | null;
}

/** Причины недоступности сравнения — состояние данных, а не ошибка запроса. */
export type ComparisonReason =
  | 'NOT_APPLICABLE_FOR_YTD'
  | 'NO_PREVIOUS_PERIOD_IN_YEAR'
  | 'PREVIOUS_PERIOD_NO_FACT'
  | 'CURRENT_PERIOD_NO_FACT'
  | 'COMPARISON_PERIOD_NO_FACT'
  | 'COMPARISON_PERIOD_NOT_AVAILABLE'
  | (string & {});

/** `PREVIOUS` — предыдущий период по умолчанию, `SELECTED` — период выбран пользователем. */
export type ComparisonBasis = 'PREVIOUS' | 'SELECTED';

/**
 * Сравнение периода A (`current`) с базой B (`previous`). `previous` — база в обоих режимах:
 * имя поля сохранено ради обратной совместимости. `adjacent` — B непосредственно предшествует
 * A: только тогда изменение можно называть MoM/QoQ.
 */
export interface Comparison {
  available: boolean;
  reason: ComparisonReason | null;
  basis: ComparisonBasis;
  adjacent: boolean;
  current: PeriodRef;
  previous: PeriodRef | null;
  totals: ComparisonMetric[];
  groups: ComparisonMetric[];
}

/** Месяц календаря из `GET /api/v1/periods`: статус факта и есть ли что сравнивать. */
export interface CatalogMonth {
  period: PeriodString;
  month: number;
  quarter: number;
  status: PeriodStatus;
  has_fact: boolean;
}

export interface CatalogYear {
  year: number;
  has_fact: boolean;
  months: CatalogMonth[];
}

export interface PeriodCatalog {
  dataset_type: string;
  years: CatalogYear[];
}

/** Вклад строки справочника в отклонение: арифметика, а не причина. */
export interface DriverItem {
  group_code: string;
  group_name: string;
  kind: GroupKind;
  category_code: string | null;
  category_name: string | null;
  level: DriverLevel;
  base: DecimalString | null;
  current: DecimalString | null;
  contribution: DecimalString;
  share_pct: DecimalString | null;
}

export type DriverReason =
  | 'NO_FACT_IN_PERIOD'
  | 'NO_PLAN_FOR_PERIOD'
  | 'NO_COMPARABLE_PERIOD'
  | 'NO_FACT_IN_COMPARISON_PERIOD'
  | (string & {});

export interface DriverSet {
  kind: DriverSetKind;
  available: boolean;
  reason: DriverReason | null;
  total: DecimalString | null;
  attributed: DecimalString | null;
  /** Часть отклонения без плана по категориям. Не ноль: её просто не на что разложить. */
  unattributed: DecimalString | null;
  items: DriverItem[];
}

export interface Drivers {
  variance: DriverSet;
  comparison: DriverSet;
}

export interface Rankings {
  limit: number;
  variance: DriverItem[];
  growth: DriverItem[];
  decline: DriverItem[];
}

export interface DatasetState {
  dataset_type: DatasetType;
  active_periods: number;
  first_period: PeriodString | null;
  last_period: PeriodString | null;
  last_applied_at: string | null;
}

export interface PeriodStatusEntry {
  period: PeriodString;
  status: PeriodStatus;
}

export interface DataQuality {
  plan_version_code: string | null;
  opening_balance_confirmed: boolean | null;
  last_applied_at: string | null;
  last_applied_dataset: DatasetType | null;
  datasets: DatasetState[];
  period_statuses: PeriodStatusEntry[];
}

/**
 * Утверждение backend: код и машинные значения без готового текста. Фразу собирает frontend
 * (`components/dashboard/statements.ts`), поэтому суммы форматируются в одном месте.
 */
export interface Statement {
  code: string;
  severity: StatementSeverity;
  values: Record<string, string | number | null>;
}

export interface DashboardFilters {
  group: string | null;
  category: string | null;
}

/**
 * Накопленный итог года для выбранного периода (D46): непрерывная цепочка CLOSED-месяцев
 * от января до конца выбранного периода. Открытый и NO_DATA-месяц в итог не входят; пустая
 * цепочка — `periods: []` и `null` в показателях, а не ноль.
 */
export interface YtdTotals {
  income: MetricValues;
  expenses: MetricValues;
  net_cashflow: MetricValues;
}

export interface Ytd {
  periods: PeriodString[];
  period_from: PeriodString | null;
  period_to: PeriodString | null;
  totals: YtdTotals;
  groups: FinanceGroup[];
}

export interface DashboardResponse {
  meta: DashboardMeta;
  finance_summary: FinanceSummary;
  plan_fact: PlanFact;
  cashflow: Cashflow;
  structures: Structures;
  top_expenses: TopExpenses;
  dynamics: Dynamics;
  headcount: Headcount;
  limits: Limits;
  selected_period: PeriodRef | null;
  ytd: Ytd | null;
  comparison: Comparison | null;
  drivers: Drivers | null;
  rankings: Rankings | null;
  data_quality: DataQuality | null;
  insights: Statement[];
  alerts: Statement[];
  filters: DashboardFilters | null;
}

// --- детализация факта (`GET /api/v1/finance/details`) --------------------------------------

/**
 * Строка факта источника. `operation_date` в текущих данных — всегда первое число месяца:
 * суточной аналитики в системе нет.
 */
export interface FactDetailRow {
  period: PeriodString;
  operation_date: string;
  group_code: string;
  group_name: string;
  category_code: string;
  category_name: string;
  /** Площадка известна только по строкам факта; в плане её нет. */
  site_code: string | null;
  site_name: string | null;
  amount: DecimalString;
  source_ref: string | null;
  description: string | null;
}

export interface FactDetailsResponse {
  selected_period: PeriodRef;
  /** Сколько строк всего при этом фильтре, а не сколько отдано на странице. */
  total_rows: number;
  limit: number;
  offset: number;
  filters: DashboardFilters;
  rows: FactDetailRow[];
}

export type ApiErrorCode =
  | 'MAIL_UNAVAILABLE'
  | 'AUTH_REQUIRED'
  /** Ограничение частоты на стороне Nginx (этап 13B): backend этот код не возвращает. */
  | 'RATE_LIMITED'
  | 'FORBIDDEN'
  | 'CSRF_FAILED'
  | 'INVALID_OR_EXPIRED_CODE'
  | 'USER_NOT_FOUND'
  | 'USER_ALREADY_EXISTS'
  | 'EMAIL_DOMAIN_NOT_ALLOWED'
  | 'CANNOT_MODIFY_SELF_ACCESS'
  | 'CANNOT_DELETE_SELF'
  | 'DELETE_CONFIRMATION_MISMATCH'
  | 'LAST_ACTIVE_ADMIN_REQUIRED'
  | 'IMPORT_NOT_FOUND'
  | 'IMPORT_INVALID_STATE'
  | 'IMPORT_FILE_TOO_LARGE'
  | 'IMPORT_FILE_TYPE_UNSUPPORTED'
  | 'IMPORT_FILE_REJECTED'
  | 'IMPORT_DUPLICATE'
  | 'IMPORT_HAS_ERRORS'
  | 'IMPORT_APPLY_NOT_ALLOWED'
  | 'IMPORT_ROLLBACK_NOT_ALLOWED'
  | 'IMPORT_ACTIVATION_NOT_ALLOWED'
  | 'IMPORT_PERIODS_OUT_OF_SCOPE'
  | 'IMPORT_CANCEL_NOT_ALLOWED'
  | 'IMPORT_FILE_UNAVAILABLE'
  | 'PERIOD_CLOSED'
  | 'PERIOD_NOT_FOUND'
  | 'PERIOD_STATUS_CONFLICT'
  | 'OPENING_BALANCE_NOT_FOUND'
  | 'OPENING_BALANCE_NOT_ACTIVE'
  | 'PLAN_VERSION_NOT_FOUND'
  | 'PLAN_VERSION_NOT_READY'
  | 'YEAR_NOT_AVAILABLE'
  | 'DIMENSION_NOT_AVAILABLE'
  | 'LIMIT_ARTICLE_NOT_FOUND'
  | 'GGE_GROUP_NOT_FOUND'
  | 'DATA_STATE_INCONSISTENT'
  | 'INTERNAL_ERROR';

/** Замечание проверки файла в ответе об отказе приёма (`IMPORT_FILE_*`). */
export interface ApiErrorIssue {
  code: string;
  message: string;
  sheet: string | null;
  row: number | null;
  column: string | null;
}

export interface ApiErrorBody {
  error: {
    code: ApiErrorCode;
    message: string;
    batch_id?: number;
    issues?: ApiErrorIssue[];
  };
}

// --- Аутентификация (Authentication API v1, этап 8) ---------------------------------------

/** Роли backend. Список открытый: неизвестная роль не ломает разбор ответа. */
export type RoleCode = 'USER' | 'ADMIN' | (string & {});

export interface AuthUser {
  email: string;
  full_name: string | null;
  roles: RoleCode[];
}

/**
 * Ответ `verify-code` и `/me`. Токена сессии здесь нет и быть не может: он живёт только в
 * HttpOnly-cookie, которую frontend не читает.
 */
export interface AuthSession {
  user: AuthUser;
  /** Окончание сессии (UTC, ISO 8601). Только для сведения: решает сервер. */
  expires_at: string;
}

// --- Управление пользователями (Admin API, этап 10) ----------------------------------------

/** Роли, которые назначает администратор. */
export type AssignableRole = 'USER' | 'ADMIN';

export interface AdminUser {
  /** Идентификатор для Admin API; в пользовательских API не появляется. */
  id: number;
  email: string;
  full_name: string | null;
  is_active: boolean;
  roles: RoleCode[];
  created_at: string;
  last_login_at: string | null;
}

export interface AdminUserList {
  items: AdminUser[];
  total: number;
  limit: number;
  offset: number;
}

export interface CreateUserBody {
  email: string;
  full_name: string | null;
  roles: AssignableRole[];
}

/** PATCH: передаются только изменённые поля; email неизменяем. */
export interface UpdateUserBody {
  full_name?: string | null;
  is_active?: boolean;
  roles?: AssignableRole[];
}

// --- Загрузка данных (Admin API, этап 11) ------------------------------------------------------

/**
 * Код набора данных. Список наборов приходит с backend (`GET /admin/imports/datasets`) и во
 * frontend не дублируется.
 */
export type DatasetType = string;

export type ImportStatus =
  | 'UPLOADED'
  | 'VALIDATING'
  | 'VALIDATION_FAILED'
  | 'VALIDATED'
  | 'APPLIED'
  | 'SUPERSEDED'
  | 'ROLLED_BACK'
  | 'CANCELLED';

export type ImportApplyBlockReason =
  | 'STATUS'
  | 'HAS_ERRORS'
  | 'PENDING_BUSINESS_CONFIRMATION'
  | 'UNSUPPORTED_SOURCE'
  | 'PERIOD_CLOSED';

export type ImportRollbackBlockReason =
  | 'STATUS'
  | 'UNSUPPORTED_SOURCE'
  | 'NOT_LATEST_VERSION'
  | 'PERIOD_CLOSED';

export type IssueSeverity = 'ERROR' | 'WARNING' | 'INFO';

export interface ImportDataset {
  dataset_type: DatasetType;
  title: string;
  requires_plan_version: boolean;
  /** Год загрузки выбирает пользователь: из файла он не выводится (LIMITS_INPUT, 2.5E). */
  requires_year: boolean;
  /** Данные можно актуализировать за выбранные месяцы; иначе набор применяется целиком. */
  supports_partial_periods: boolean;
  can_apply: boolean;
}

export interface PlanVersion {
  code: string;
  name: string;
  year: number;
  status: 'DRAFT' | 'ACTIVE' | 'ARCHIVED';
}

export interface ImportCatalog {
  datasets: ImportDataset[];
  plan_versions: PlanVersion[];
  max_file_size_bytes: number;
  /** Годы календаря: из них выбирается год загрузки там, где его задаёт пользователь. */
  years: number[];
}

export interface ImportCounts {
  source_rows: number;
  accepted_rows: number;
  rejected_rows: number;
  skipped_rows: number;
  errors: number;
  warnings: number;
}

export interface ImportListItem {
  batch_id: number;
  dataset_type: DatasetType;
  status: ImportStatus;
  /** `EXCEL` — шаблон; `LEGACY_NOVA` — начальная миграция. */
  source_system: string;
  original_filename: string | null;
  created_at: string;
  created_by: string | null;
  applied_at: string | null;
  year: number;
  version_no: number;
  period_from: PeriodString;
  period_to: PeriodString;
  counts: ImportCounts;
  /** Оригинал файла удалён из хранилища; загрузка и её история остались (2.5G). */
  file_deleted: boolean;
}

/** Строка истории: можно ли откатить загрузку — те же правила, что в деталях. */
export interface ImportHistoryItem extends ImportListItem {
  can_rollback: boolean;
  rollback_block_reason: ImportRollbackBlockReason | null;
  /** Периоды, где версия активна сейчас (2.5B). */
  active_periods: PeriodString[];
  /** Периоды, где версия когда-либо была активна: из них выбирают при активации (2.5C). */
  scope_periods: PeriodString[];
  is_fully_active: boolean;
  can_activate: boolean;
  activation_block_reason: ImportActivationBlockReason | null;
  can_cancel: boolean;
  cancel_block_reason: ImportCancelBlockReason | null;
}

export type ImportActivationBlockReason =
  | 'STATUS'
  | 'NEVER_APPLIED'
  | 'UNSUPPORTED_SOURCE'
  | 'PERIOD_CLOSED'
  | 'OUT_OF_SCOPE'
  | 'PARTIAL_NOT_SUPPORTED';

export type ImportCancelBlockReason =
  | 'ALREADY_CANCELLED'
  | 'IN_PROGRESS'
  | 'APPLIED'
  | 'UNSUPPORTED_SOURCE';

export interface ActivationPreviewPeriod {
  period: PeriodString;
  current: RestoredVersion | null;
  already_active: boolean;
  closed: boolean;
  /** Период входит в выбор; без выбора выбран весь scope версии (2.5C). */
  selected: boolean;
}

export interface ActivationPreview {
  batch_id: number;
  dataset_type: DatasetType;
  version_no: number;
  original_filename: string | null;
  can_activate: boolean;
  activation_block_reason: ImportActivationBlockReason | null;
  is_fully_active: boolean;
  /** Можно ли выбирать отдельные периоды: у годовых наборов — нет. */
  supports_partial: boolean;
  /** Весь scope версии; выбранные периоды помечены `selected`. */
  periods: ActivationPreviewPeriod[];
  scope_periods: PeriodString[];
  selected_periods: PeriodString[];
  switching_periods: PeriodString[];
  no_op_periods: PeriodString[];
  closed_periods: PeriodString[];
  out_of_scope: PeriodString[];
}

export interface ActivationResult {
  changed: boolean;
  selected_periods: PeriodString[];
  periods: PeriodString[];
  no_op_periods: PeriodString[];
  opened_periods: PeriodString[];
  details: ImportDetails;
}

export interface CancellationResult {
  changed: boolean;
  file_removed: boolean;
  details: ImportDetails;
}

export interface ImportList {
  items: ImportHistoryItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface ImportIssue {
  severity: IssueSeverity;
  code: string;
  message: string;
  sheet: string | null;
  row: number | null;
  column: string | null;
  value: string | null;
}

export interface ImportSummaryLine {
  /** Группа, группа персонала, площадка или статья; `null` — без привязки (остаток по организации). */
  label: string | null;
  amount_rub: DecimalString | null;
  values: number;
}

export type SummaryDimension = 'GROUP' | 'PERSONNEL_GROUP' | 'SITE' | 'LIMIT_ARTICLE';
export type SummaryMeasure = 'AMOUNT' | 'BUDGET' | 'ACTUAL_YEAR';

/** Раздел листа «Лимиты»; `OTHER` — блок «Прочее» (фаза 2.3B). */
export type LimitSection = 'PERSONNEL' | 'TMC' | 'SUBCONTRACT' | 'OTHER';
/** Маппинг статьи лимита на категории на дату актуальности (D114). */
export type LimitMappingStatus = 'CONFIRMED' | 'UNCONFIRMED' | 'MISSING';

export interface LimitArticlePreview {
  code: string;
  name: string;
  section: LimitSection | null;
  /** Группа ГГЭ статьи; `null` — у статьи нет лимита ГГЭ. */
  gge_group: string | null;
  /** `null` — не задано (не ноль). */
  budget_rub: DecimalString | null;
  historical_actual_rub: DecimalString | null;
  historical_actual_as_of: string | null;
  note: string | null;
  mapping_status: LimitMappingStatus;
  categories: string[];
}

export interface GgeGroupPreview {
  code: string;
  name: string;
  /** Лимит ГГЭ в текущих ценах, с которым сравнивается факт. */
  limit_rub: DecimalString;
  /** Корректировка источника, уже учтённая в лимите; показывается справочно. */
  adjustment_rub: DecimalString | null;
  adjustment_note: string | null;
  members: string[];
}

/** Сводка файла лимитов (шаблон версии 2): введённые значения; факт лимитов здесь не считается. */
export interface LimitsPreview {
  as_of_date: string | null;
  articles_count: number;
  gge_groups_count: number;
  /** Сумма заданных бюджетов статей файла — не общий бюджет проекта. */
  budget_total_rub: DecimalString | null;
  articles: LimitArticlePreview[];
  gge_groups: GgeGroupPreview[];
}

export interface ImportSummary {
  dimension: SummaryDimension;
  /** `null` — значения не суммируются (численность). */
  measure: SummaryMeasure | null;
  periods: PeriodString[];
  total_amount_rub: DecimalString | null;
  lines: ImportSummaryLine[];
  as_of_dates: string[];
  empty_values: number;
  /** Лимиты: статьи и лимиты ГГЭ файла; у других наборов `null`. */
  limits?: LimitsPreview | null;
}

export interface ReplacedVersion {
  period: PeriodString;
  batch_id: number;
}

export interface ImportDetails extends ImportListItem {
  validated_at: string | null;
  applied_by: string | null;
  unit: string | null;
  plan_version: PlanVersion | null;
  can_apply: boolean;
  apply_block_reason: ImportApplyBlockReason | null;
  can_rollback: boolean;
  rollback_block_reason: ImportRollbackBlockReason | null;
  can_activate: boolean;
  activation_block_reason: ImportActivationBlockReason | null;
  is_fully_active: boolean;
  can_cancel: boolean;
  cancel_block_reason: ImportCancelBlockReason | null;
  /** Оригинал файла можно удалить из хранилища (2.5G). */
  can_delete_file: boolean;
  file_delete_block_reason: ImportFileDeleteBlockReason | null;
  summary: ImportSummary | null;
  active_periods: PeriodString[];
  /** Периоды, где версия когда-либо была активна (2.5C). */
  scope_periods: PeriodString[];
  replaced_versions: ReplacedVersion[];
  closed_periods: PeriodString[];
  issues: ImportIssue[];
}

/** Почему оригинал файла нельзя удалить. */
export type ImportFileDeleteBlockReason = 'NO_FILE' | 'UNSUPPORTED_SOURCE';

/**
 * Дата актуализации данных (2.5G): ручная отметка администратора. `null` — не установлена.
 * Она не связана ни с датой загрузки, ни с датой операции и сама не меняется.
 */
export interface ActualizationDate {
  value: string | null;
  updated_at: string | null;
  updated_by: string | null;
}

/** Что осталось от удалённой учётной записи: личность из аудита (2.5G). */
export interface DeletedUser {
  user_id: number;
  email: string;
  full_name: string | null;
  revoked_sessions: number;
  removed_roles: number;
}

export interface UploadImportBody {
  datasetType: DatasetType;
  file: File;
  planVersionCode?: string;
  planVersionName?: string;
  /** Год загрузки; обязателен там, где набор данных его требует (LIMITS_INPUT). */
  year?: number;
}

// --- Версии плана (Admin API, этап 12) -----------------------------------------------------------

export type PlanActivationBlockReason = 'ALREADY_ACTIVE' | 'NO_APPLIED_DATA';

export interface PlanCoverage {
  first_period: PeriodString | null;
  last_period: PeriodString | null;
  /** Месяцев года с применёнными данными плана. */
  covered_months: number;
  covered_periods: PeriodString[];
  /** Покрыты все 12 месяцев года. */
  is_complete: boolean;
  plan_rows: number;
}

export interface AdminPlanVersion {
  id: number;
  year: number;
  code: string;
  name: string;
  status: PlanVersion['status'];
  /** Каноническое состояние backend: версию использует Dashboard за этот год. */
  is_active: boolean;
  activated_at: string | null;
  activated_by: string | null;
  coverage: PlanCoverage;
  has_applied_data: boolean;
  can_activate: boolean;
  activation_block_reason: PlanActivationBlockReason | null;
}

export interface AdminPlanVersionList {
  /** Годы календаря. */
  years: number[];
  items: AdminPlanVersion[];
}

// --- Периоды факта (фаза 2.1A): закрытие и переоткрытие -------------------------------------

/**
 * Поля строки периода — по одному на набор со статусами (финансовый факт и численность). Коды
 * наборов приходят с backend в `dataset_type` и во frontend не дублируются.
 */
export type PeriodDatasetField = 'fin_fact' | 'headcount_fact';
export type CloseBlockReason = 'ALREADY_CLOSED' | 'NO_DATA';
export type ReopenBlockReason = 'ALREADY_OPEN' | 'NO_DATA';

/**
 * Последствие действия для итога с начала года (непрерывная цепочка CLOSED от января, D46).
 * Считает backend тем же правилом, что Dashboard; frontend его только пересказывает.
 */
export interface PeriodActionEffect {
  ytd_through_before: PeriodString | null;
  ytd_through_after: PeriodString | null;
  /** Закрываемый месяц войдёт в итог с начала года. */
  enters_ytd: boolean;
  /** Первый незакрытый месяц раньше закрываемого: пока он открыт, месяц в итог не войдёт. */
  blocking_period: PeriodString | null;
  /** Месяцы, которые выпадут из итога после переоткрытия. */
  leaves_ytd: PeriodString[];
}

export interface PeriodDatasetState {
  dataset_type: DatasetType;
  status: PeriodStatus;
  changed_at: string | null;
  changed_by: string | null;
  reason: string | null;
  can_close: boolean;
  close_block_reason: CloseBlockReason | null;
  can_reopen: boolean;
  reopen_block_reason: ReopenBlockReason | null;
  close_effect: PeriodActionEffect | null;
  reopen_effect: PeriodActionEffect | null;
}

export interface AdminPeriod {
  period: PeriodString;
  year: number;
  /** Дата ISO `"2026-09-29"`, на которую актуальны данные месяца; `null` — не актуализирован. */
  actualization_date: string | null;
  month: number;
  fin_fact: PeriodDatasetState;
  headcount_fact: PeriodDatasetState;
}

export interface AdminPeriodList {
  year: number;
  /** Годы календаря. */
  years: number[];
  fin_fact_ytd_through: PeriodString | null;
  headcount_fact_ytd_through: PeriodString | null;
  items: AdminPeriod[];
}

/** Итог ручной простановки даты актуализации (2.5J). */
export interface PeriodActualizationDate {
  selected_periods: PeriodString[];
  /** Прежняя дата каждого выбранного месяца; `null` — даты не было. */
  previous_dates: Record<string, string | null>;
  new_date: string;
  /** Ложно, если у всех выбранных месяцев уже была эта дата. */
  changed: boolean;
}

export interface PeriodStatusChange {
  dataset_type: DatasetType;
  period: PeriodString;
  from_status: PeriodStatus;
  to_status: PeriodStatus;
  /** Ложно, если период уже был в нужном статусе (например, его только что закрыл другой администратор). */
  changed: boolean;
}

/** Загрузка, которая станет активной после отката. */
export interface RestoredVersion {
  batch_id: number;
  version_no: number;
  original_filename: string | null;
  applied_at: string | null;
  status: ImportStatus;
}

/** Период отката: что станет активным; `restores = null` — данных за период не останется. */
export interface RollbackPreviewPeriod {
  period: PeriodString;
  restores: RestoredVersion | null;
}

/** Что сделает откат по текущему состоянию версий (только чтение). */
export interface RollbackPreview {
  batch_id: number;
  can_rollback: boolean;
  rollback_block_reason: ImportRollbackBlockReason | null;
  periods: RollbackPreviewPeriod[];
}

// --- Начальный остаток (фаза 2.2A): активное значение года и подтверждение ------------------

export interface OpeningBalanceSite {
  /** `null` — остаток по организации в целом. */
  site_code: string | null;
  site_name: string | null;
  amount: DecimalString;
}

export interface OpeningBalanceConfirmation {
  confirmed_at: string;
  confirmed_by: string | null;
  reason: string | null;
}

export interface ActiveOpeningBalance {
  year: number;
  balance_date: string;
  amount: DecimalString;
  is_confirmed: boolean;
  source_ref: string | null;
  /** Загрузка, чьё значение сейчас активно; подтверждение относится к ней. */
  batch_id: number;
  version_no: number;
  original_filename: string | null;
  applied_at: string | null;
  applied_by: string | null;
  items: OpeningBalanceSite[];
  confirmation: OpeningBalanceConfirmation | null;
  can_confirm: boolean;
  confirm_block_reason: 'ALREADY_CONFIRMED' | null;
}

export interface OpeningBalanceOverview {
  year: number;
  years: number[];
  /** `null` — у года нет применённого начального остатка. */
  balance: ActiveOpeningBalance | null;
}

export interface OpeningBalanceConfirmResult extends OpeningBalanceOverview {
  /** Ложно, если остаток уже был подтверждён. */
  changed: boolean;
}

// --- Справка (`GET /api/v1/reference`, 2.5E) -------------------------------------------

/** Статья состава Справки: сумма факта и доля от итога раздела. */
export interface ReferenceLine {
  code: string;
  name: string;
  /** `null` — данных нет; это не ноль (D45). */
  amount: DecimalString | null;
  /** `null` — доля не определена: итог раздела нулевой или его нет. */
  share_pct: DecimalString | null;
}

/** Группа справочника с полным составом статей. */
export interface ReferenceGroup extends ReferenceLine {
  items: ReferenceLine[];
}

export type ReferenceSectionKind = 'INCOME' | 'EXPENSES';

/** Раздел Справки: итог — знаменатель всех долей раздела. */
export interface ReferenceSection {
  kind: ReferenceSectionKind;
  total: DecimalString | null;
  groups: ReferenceGroup[];
}

export interface ReferenceResponse {
  meta: DashboardMeta;
  income: ReferenceSection;
  expenses: ReferenceSection;
}
