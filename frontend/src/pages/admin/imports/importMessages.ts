// Modified for the Nova BI demo edition. See NOTICE.
/**
 * Тексты раздела «Загрузка данных». Коды backend пользователю не показываются: у каждого
 * случая — стабильный текст. Подписи статусов и причин — справочник интерфейса, а не список
 * наборов данных (наборы приходят с backend).
 */

import type { ApiError } from '../../../api/client';
import type {
  ImportActivationBlockReason,
  ImportApplyBlockReason,
  ImportCancelBlockReason,
  ImportRollbackBlockReason,
  ImportStatus,
  IssueSeverity,
  SummaryDimension,
  SummaryMeasure,
} from '../../../api/types';
import { ADMIN_MESSAGES, adminErrorMessage } from '../messages';

export const IMPORT_MESSAGES = {
  duplicate: 'Такой файл уже был загружен',
  openExisting: 'Открыть существующую загрузку',
  limitsPending: 'Снимок факта лимитов не применяется',
  limitsHint:
    'Файл можно загрузить и проверить, но в отчёты он не попадёт: факт лимитов считается из финансового факта, а снимок из Excel не используется.',
  periodClosed:
    'Месяц уже закрыт: его данные считаются окончательными, поэтому загрузку применить нельзя. Чтобы изменить закрытый месяц, его сначала открывают.',
  unsupported: 'Поддерживаются только файлы Excel в формате .xlsx.',
  rejected: 'Файл не подходит для загрузки выбранного типа данных.',
  hasErrors: 'В файле есть ошибки. Исправьте файл и загрузите его заново.',
  actualized: 'Данные актуализированы за выбранные месяцы.',
  fileDeleted: 'Файл удалён из хранилища. Данные и история загрузки остались.',
  fileAlreadyDeleted: 'Файл уже был удалён: удалять нечего.',
  revalidationFailed: 'Повторная проверка перед применением нашла ошибки — загрузка отменена.',
  invalidState: 'Состояние загрузки изменилось. Обновите страницу.',
  rollbackNotAllowed: 'Откатить можно только последнюю применённую загрузку из шаблона Excel.',
  notLatest: 'Эту загрузку уже заменила более новая версия: откатить можно только последнюю.',
  unsupportedSource: 'Историческая загрузка не применяется и не откатывается из интерфейса.',
  rollbackStatus: 'Откатить можно только применённую загрузку.',
  rollbackPeriodClosed:
    'Месяц закрыт: его данные считаются окончательными, поэтому загрузку откатить нельзя. Чтобы изменить закрытый месяц, его сначала открывают.',
  // Активация сохранённой версии и отмена непринятой загрузки (2.5B).
  activationStatus: 'Активировать можно только версию, которая уже применялась.',
  activationNeverApplied: 'Эта загрузка ни разу не применялась: активировать нечего.',
  activationPeriodClosed:
    'В периодах этой версии есть закрытый месяц: переключение запрещено целиком. Чтобы вернуть версию, месяц сначала открывают.',
  activationNotAllowed: 'Эту версию нельзя сделать активной.',
  // Выбор периодов активации (2.5C).
  activationOutOfScope:
    'Часть выбранных месяцев не входит в эту версию: активировать можно только те периоды, где она уже была применена. Обновите страницу и выберите периоды заново.',
  activationPartialNotSupported:
    'Этот набор данных активируется целиком: выбор отдельных месяцев для него не поддерживается.',
  activationPeriodsRequired: 'Выберите хотя бы один месяц.',
  cancelAlready: 'Загрузка уже отменена.',
  cancelInProgress: 'Файл ещё проверяется: дождитесь окончания проверки.',
  cancelApplied: 'Загрузка уже применена: её версия остаётся в истории и отменить её нельзя.',
  cancelNotAllowed: 'Эту загрузку нельзя отменить.',
  notFound: 'Загрузка не найдена.',
  notApplied:
    'Файл проверен, но данные ещё не внесены в систему: Dashboard не изменится, пока вы не нажмёте «Применить данные».',
  replaced: 'Применение заменит активные данные за периоды:',
  planVersionInactive:
    'Версия плана не активна: применённый план появится в Dashboard только после активации версии.',
  planAppliedNotActive: 'Данные применены, версия плана не активна',
  planVersionInUse: 'используется в Dashboard',
  planVersionNotInUse: 'не активна',
  goToPlanVersions: 'Перейти к версиям плана',
  uploaded: 'Файл проверен. Проверьте сводку и примените данные.',
  uploadedWithErrors: 'Файл проверен: найдены ошибки.',
  applied: 'Данные применены',
  rolledBack: 'Загрузка откачена',
  activated: 'Версия сделана активной',
  alreadyActive: 'Эта версия и так активна — ничего не изменилось',
  cancelled: 'Загрузка отменена, файл удалён',
  templateFailed: 'Не удалось скачать шаблон',
  chooseFile: 'Выберите файл .xlsx',
  reasonRequired: 'Укажите причину отката',
  noIssues: 'Замечаний нет',
  issuesTitle: 'Замечания проверки',
  showIssues: 'Показать замечания',
  applyCta: 'Чтобы применить данные, нажмите «Применить данные».',
} as const;

/**
 * Пояснения к статусам загрузки человеческим языком: показываются подсказкой у метки статуса.
 */
export const STATUS_HINTS: Readonly<Record<ImportStatus, string>> = {
  UPLOADED: 'Файл принят системой и поставлен на проверку.',
  VALIDATING: 'Файл проверяется: идёт разбор строк.',
  VALIDATION_FAILED:
    'В файле найдены ошибки, поэтому данные не приняты. Исправьте файл и загрузите его заново.',
  VALIDATED: 'Файл успешно проверен. Его данные ещё не внесены в рабочие данные системы.',
  APPLIED: 'Данные внесены в систему и участвуют в расчётах Dashboard.',
  SUPERSEDED: 'Данные этой загрузки заменены более новой загрузкой за те же периоды.',
  ROLLED_BACK: 'Загрузка отменена: система вернулась к данным, которые были до неё.',
  CANCELLED: 'Загрузка прервана и данные не внесены.',
};

/**
 * Короткая причина, по которой применение недоступно: для подсказки у метки статуса, где нет
 * места длинному тексту. Саму причину определяет backend (`apply_block_reason`).
 */
const APPLY_BLOCK_SHORT: Readonly<Record<ImportApplyBlockReason, string>> = {
  STATUS: 'Применение недоступно в текущем состоянии загрузки.',
  HAS_ERRORS: 'Применение недоступно: в файле есть ошибки.',
  PENDING_BUSINESS_CONFIRMATION:
    'Применение недоступно: снимок факта лимитов не используется — факт считается из финансового факта.',
  UNSUPPORTED_SOURCE: 'Применение недоступно: историческая загрузка не применяется из интерфейса.',
  PERIOD_CLOSED: 'Применение недоступно: период уже закрыт.',
};

/**
 * Пояснение к статусу загрузки. Для проверенной, но не применённой загрузки текст зависит от
 * того, разрешает ли backend применение: при `can_apply = true` подсказываем следующий шаг, иначе
 * называем причину блокировки из `apply_block_reason`. Своей логики доступности здесь нет; если
 * состояние применения неизвестно (в списке загрузок его нет), показывается только общая часть.
 */
export function statusHint(
  status: string,
  apply?: { canApply: boolean; blockReason: ImportApplyBlockReason | null },
): string | null {
  const base = STATUS_HINTS[status as ImportStatus] ?? null;
  if (base === null || status !== 'VALIDATED' || apply === undefined) {
    return base;
  }
  if (apply.canApply) {
    return `${base} ${IMPORT_MESSAGES.applyCta}`;
  }
  // Неизвестная причина с backend лучше отсутствия текста: показываем хотя бы общую часть.
  const blocked = apply.blockReason === null ? undefined : APPLY_BLOCK_SHORT[apply.blockReason];
  return blocked === undefined ? base : `${base} ${blocked}`;
}

/**
 * Что означает замечание проверки для пользователя. Технический код не показывается: он служит
 * только ключом к этому объяснению.
 */
export const ISSUE_EXPLANATIONS: Readonly<Record<string, string>> = {
  DUPLICATE_FILE: 'Такой же файл уже загружали раньше. Проверьте, что это не повтор.',
  AS_OF_DATE_UNCONFIRMED:
    'Дата, на которую актуальны значения, взята из файла и пока не подтверждена бизнесом.',
  PARTIAL_ROW: 'В строке заполнена только часть обязательных полей — строка не принята.',
  NEGATIVE_AMOUNT: 'Сумма отрицательная. Так бывает при возвратах и корректировках — проверьте строку.',
  NEGATIVE_EXPENSE_AMOUNT:
    'Отрицательная сумма расхода. Так бывает при сторно и корректировках, поэтому загрузка не запрещена — проверьте знак в файле. Система его не исправляет.',
  NEGATIVE_VALUE: 'Численность не может быть отрицательной.',
  MISSING_SITE: 'Не указана площадка, и у категории нет площадки по умолчанию.',
  DUPLICATE_ROW: 'Такая же строка уже есть в файле: остаётся одна из них.',
  UNKNOWN_CATEGORY: 'Такой категории нет в справочнике. Выберите значение из выпадающего списка.',
  UNKNOWN_GROUP: 'Такой группы нет в справочнике. Выберите значение из выпадающего списка.',
  UNKNOWN_SITE: 'Такой площадки нет в справочнике. Выберите значение из выпадающего списка.',
  UNKNOWN_PERSONNEL_GROUP:
    'Такой группы персонала нет в справочнике. Выберите значение из выпадающего списка.',
  UNKNOWN_LIMIT_ARTICLE: 'Такой статьи лимита нет в справочнике.',
  UNKNOWN_PERIOD: 'Этого месяца нет в календаре системы.',
  INVALID_PERIOD: 'Не удалось понять месяц. Выберите месяц из списка или укажите дату этого месяца.',
  INVALID_DATE: 'Не удалось понять дату. Формат — дд.мм.гггг.',
  INVALID_DECIMAL: 'Значение не похоже на число. Разделитель дробной части — запятая.',
  INVALID_INTEGER: 'Ожидается целое число.',
  INVALID_YEAR: 'Год указан неверно.',
  INVALID_SHIFT_RULE: 'Выберите значение «Отнести к» из списка.',
  AMOUNT_OUT_OF_RANGE: 'Сумма слишком большая для хранения.',
  FORMULA_NOT_ALLOWED: 'В ячейке формула. В шаблон вносятся только значения.',
  EXCEL_ERROR_VALUE: 'В ячейке ошибка Excel, например #Н/Д.',
  PLAN_LEVEL_CONFLICT: 'План задан и на уровне группы, и по категориям — оставьте один вариант.',
  MIXED_AS_OF_DATE: 'В файле несколько разных дат актуальности.',
  PERIOD_CLOSED: 'Период закрыт: чтобы изменить данные, его нужно сначала открыть.',
  LEGACY_PLACEHOLDER_ROW: 'Строка-заготовка исходной книги без данных — она пропущена.',
  LEGACY_OUT_OF_SCOPE_ROW: 'Строка относится к месяцу за пределами переноса — она пропущена.',
  LEGACY_CONSTANT_WITHOUT_SOURCE:
    'Значение введено в книге вручную, без формулы-источника: площадка взята по умолчанию.',
  CATEGORY_GROUP_MISMATCH:
    'Категория не относится к указанной группе. Группу определяет справочник категорий: исправьте группу или категорию в файле.',
  INACTIVE_CATEGORY: 'Категория больше не используется в справочнике.',
  INACTIVE_SITE: 'Площадка больше не используется в справочнике.',
  INACTIVE_PERSONNEL_GROUP: 'Группа персонала больше не используется в справочнике.',
  INACTIVE_LIMIT_ARTICLE: 'Статья лимита больше не используется в справочнике.',
  SCOPE_UNDETERMINED: 'Не удалось определить, за какие периоды эти данные.',
  PLAN_VERSION_CONFLICT: 'Версия плана с таким кодом или названием уже существует.',
  UNKNOWN_GGE_GROUP: 'Такой группы ГГЭ нет в справочнике. Выберите значение из выпадающего списка.',
  INACTIVE_GGE_GROUP: 'Группа ГГЭ больше не используется в справочнике.',
  INVALID_BUDGET: 'Бюджет статьи не может быть отрицательным.',
  INVALID_HISTORICAL_DATE: 'Дата исторического факта не может быть позже даты актуальности.',
  INVALID_GGE_LIMIT: 'Лимит ГГЭ должен быть больше нуля.',
  LIMIT_MAPPING_MISSING:
    'У статьи нет сопоставления с категориями на эту дату: факт по ней посчитать нельзя.',
  LIMIT_MAPPING_UNCONFIRMED: 'Сопоставление статьи с категориями не подтверждено.',
  BUDGET_MISSING: 'Бюджет статьи не задан: остаток по ней считаться не будет. Это не ноль.',
  HISTORICAL_ACTUAL_MISSING:
    'Исторический факт не задан: накопленный факт по статье считаться не будет. Это не ноль.',
  LIMIT_NOTE_PRESENT: 'У статьи есть примечание — прочитайте его перед применением.',
  GGE_ADJUSTMENT:
    'В лимите ГГЭ учтена корректировка источника. Проверьте сумму и комментарий к ней.',
  GGE_ADJUSTMENT_NOTE_MISSING: 'У корректировки лимита ГГЭ нет комментария с причиной.',
  GGE_LIMIT_MISSING: 'Для группы ГГЭ в файле есть статьи, но нет лимита ГГЭ.',
  GGE_GROUP_WITHOUT_ARTICLES: 'Для лимита ГГЭ в файле нет ни одной статьи этой группы.',
};

/**
 * Сообщения backend иногда заканчиваются ссылкой на внутреннее решение, например «(D34)».
 * Пользователю такой код ничего не говорит, поэтому в интерфейсе он убирается.
 */
export function humanMessage(message: string): string {
  return message.replace(/\s*\((?:D|Q|AR|DQ)-?\d+(?:\.[a-z0-9-]+)*\)\s*$/iu, '').trim();
}

/** Понятное объяснение замечания; `null` — объяснения нет, показываем только сообщение. */
export function issueExplanation(code: string): string | null {
  return ISSUE_EXPLANATIONS[code] ?? null;
}

export const STATUS_VIEW: Readonly<Record<ImportStatus, { label: string; color?: string }>> = {
  UPLOADED: { label: 'Принят' },
  VALIDATING: { label: 'Проверяется', color: 'processing' },
  VALIDATION_FAILED: { label: 'Есть ошибки', color: 'error' },
  VALIDATED: { label: 'Проверен, не применён', color: 'warning' },
  APPLIED: { label: 'Применён', color: 'success' },
  SUPERSEDED: { label: 'Заменён новой версией' },
  ROLLED_BACK: { label: 'Откачен' },
  CANCELLED: { label: 'Отменён' },
};

export const IMPORT_STATUSES = Object.keys(STATUS_VIEW) as ImportStatus[];

export function statusView(status: string): { label: string; color?: string } {
  return STATUS_VIEW[status as ImportStatus] ?? { label: status };
}

export const SEVERITY_VIEW: Readonly<Record<IssueSeverity, { label: string; color?: string }>> = {
  ERROR: { label: 'Ошибка', color: 'error' },
  WARNING: { label: 'Предупреждение', color: 'warning' },
  INFO: { label: 'Сведения' },
};

export const DIMENSION_LABELS: Readonly<Record<SummaryDimension, string>> = {
  GROUP: 'Группа',
  PERSONNEL_GROUP: 'Группа персонала',
  SITE: 'Площадка',
  LIMIT_ARTICLE: 'Статья лимита',
};

export const MEASURE_LABELS: Readonly<Record<SummaryMeasure, string>> = {
  AMOUNT: 'Сумма',
  BUDGET: 'Бюджет',
  ACTUAL_YEAR: 'Факт года',
};

export const SOURCE_LABELS: Readonly<Record<string, string>> = {
  EXCEL: 'Шаблон Excel',
  LEGACY_NOVA: 'Начальная миграция',
};

/** Причина, по которой применение недоступно; `null` — показывать нечего. */
export function applyBlockText(reason: ImportApplyBlockReason | null): string | null {
  switch (reason) {
    case 'HAS_ERRORS':
      return IMPORT_MESSAGES.hasErrors;
    case 'PENDING_BUSINESS_CONFIRMATION':
      return IMPORT_MESSAGES.limitsPending;
    case 'UNSUPPORTED_SOURCE':
      return IMPORT_MESSAGES.unsupportedSource;
    case 'PERIOD_CLOSED':
      return IMPORT_MESSAGES.periodClosed;
    default:
      return null;
  }
}

export function activationBlockText(reason: ImportActivationBlockReason | null): string | null {
  switch (reason) {
    case 'STATUS':
      return IMPORT_MESSAGES.activationStatus;
    case 'NEVER_APPLIED':
      return IMPORT_MESSAGES.activationNeverApplied;
    case 'UNSUPPORTED_SOURCE':
      return IMPORT_MESSAGES.unsupportedSource;
    case 'PERIOD_CLOSED':
      return IMPORT_MESSAGES.activationPeriodClosed;
    case 'OUT_OF_SCOPE':
      return IMPORT_MESSAGES.activationOutOfScope;
    case 'PARTIAL_NOT_SUPPORTED':
      return IMPORT_MESSAGES.activationPartialNotSupported;
    default:
      return null;
  }
}

export function cancelBlockText(reason: ImportCancelBlockReason | null): string | null {
  switch (reason) {
    case 'ALREADY_CANCELLED':
      return IMPORT_MESSAGES.cancelAlready;
    case 'IN_PROGRESS':
      return IMPORT_MESSAGES.cancelInProgress;
    case 'APPLIED':
      return IMPORT_MESSAGES.cancelApplied;
    case 'UNSUPPORTED_SOURCE':
      return IMPORT_MESSAGES.unsupportedSource;
    default:
      return null;
  }
}

export function rollbackBlockText(reason: ImportRollbackBlockReason | null): string | null {
  switch (reason) {
    case 'NOT_LATEST_VERSION':
      return IMPORT_MESSAGES.notLatest;
    case 'UNSUPPORTED_SOURCE':
      return IMPORT_MESSAGES.unsupportedSource;
    case 'PERIOD_CLOSED':
      return IMPORT_MESSAGES.rollbackPeriodClosed;
    case 'STATUS':
      return IMPORT_MESSAGES.rollbackStatus;
    default:
      return null;
  }
}

export function megabytes(bytes: number): number {
  return Math.floor(bytes / (1024 * 1024));
}

export function tooLargeMessage(maxBytes: number | null): string {
  return maxBytes === null
    ? 'Файл слишком большой.'
    : `Файл слишком большой. Максимальный размер — ${megabytes(maxBytes)} МБ.`;
}

/** Понятный текст ошибки раздела загрузок. */
export function importErrorMessage(error: ApiError, maxBytes: number | null = null): string {
  switch (error.code) {
    case 'IMPORT_DUPLICATE':
      return IMPORT_MESSAGES.duplicate;
    case 'IMPORT_FILE_TOO_LARGE':
      return tooLargeMessage(maxBytes);
    case 'IMPORT_FILE_TYPE_UNSUPPORTED':
      return IMPORT_MESSAGES.unsupported;
    case 'IMPORT_FILE_REJECTED':
      return IMPORT_MESSAGES.rejected;
    case 'IMPORT_HAS_ERRORS':
      return IMPORT_MESSAGES.revalidationFailed;
    case 'IMPORT_APPLY_NOT_ALLOWED':
      return IMPORT_MESSAGES.limitsPending;
    case 'IMPORT_ROLLBACK_NOT_ALLOWED':
      return IMPORT_MESSAGES.rollbackNotAllowed;
    case 'IMPORT_ACTIVATION_NOT_ALLOWED':
      return IMPORT_MESSAGES.activationNotAllowed;
    case 'IMPORT_PERIODS_OUT_OF_SCOPE':
      return IMPORT_MESSAGES.activationOutOfScope;
    case 'IMPORT_CANCEL_NOT_ALLOWED':
      return IMPORT_MESSAGES.cancelNotAllowed;
    case 'IMPORT_INVALID_STATE':
      return IMPORT_MESSAGES.invalidState;
    case 'IMPORT_NOT_FOUND':
      return IMPORT_MESSAGES.notFound;
    case 'IMPORT_FILE_UNAVAILABLE':
      return 'Исходный Excel недоступен: файл удалён, отсутствует или повреждён.';
    case 'PERIOD_CLOSED':
      return IMPORT_MESSAGES.periodClosed;
    default:
      // Nginx отвечает 413 без JSON, если тело больше его лимита.
      if (error.status === 413) {
        return tooLargeMessage(maxBytes);
      }
      return error.code === 'CSRF_FAILED' ? ADMIN_MESSAGES.csrf : adminErrorMessage(error);
  }
}

/** Ошибка активации версии: закрытый период объясняется словами о переключении версии. */
export function activationErrorMessage(error: ApiError): string {
  return error.code === 'PERIOD_CLOSED'
    ? IMPORT_MESSAGES.activationPeriodClosed
    : importErrorMessage(error);
}

/** Ошибка отката: закрытый период объясняется словами об откате, а не о применении. */
export function rollbackErrorMessage(error: ApiError): string {
  return error.code === 'PERIOD_CLOSED'
    ? IMPORT_MESSAGES.rollbackPeriodClosed
    : importErrorMessage(error);
}


/** Почему оригинал файла нельзя удалить (D149). */
export function fileDeleteBlockText(reason: string | null): string {
  switch (reason) {
    case 'NO_FILE':
      return 'Файла в хранилище нет: он уже удалён или загрузка была отменена.';
    case 'UNSUPPORTED_SOURCE':
      return 'Это историческая загрузка: файла в хранилище у неё не было.';
    default:
      return 'Удалять нечего.';
  }
}
