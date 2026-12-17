// Modified for the Nova BI demo edition. See NOTICE.
/**
 * Восстановление после обновления приложения, когда у открытой вкладки устарели chunks (этап 13C).
 *
 * Файлы сборки хранятся с хэшем в имени, и после выката старых файлов на сервере нет
 * (production-runtime-v1, раздел 8). Вкладка, открытая до выката, при переходе в ещё не
 * загруженный раздел запросит chunk, которого больше нет, и получит 404. Тогда страница один
 * раз перезагружается: новый `index.html` (без долгого кеша) ссылается на новые файлы.
 *
 * Защита от цикла: время последней такой перезагрузки хранится в sessionStorage. Это только
 * технический признак, не состояние входа и не учётные данные. Если за короткое окно после
 * перезагрузки ошибка повторилась, второй перезагрузки нет — раздел показывает понятную ошибку.
 * Признак снимается после успешной загрузки раздела. Без sessionStorage автоматической
 * перезагрузки нет вовсе: без признака цикл нельзя исключить.
 */

import { lazy, type ComponentType, type LazyExoticComponent } from 'react';

export const RELOAD_GUARD_KEY = 'nova-bi:chunk-reload-at';
/** Окно, в течение которого повторная ошибка считается «перезагрузка не помогла». */
export const RELOAD_GUARD_WINDOW_MS = 30_000;

interface GuardStorage {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

export interface RecoveryEnvironment {
  storage: () => GuardStorage | null;
  reload: () => void;
  now: () => number;
}

function sessionStorageOrNull(): GuardStorage | null {
  try {
    const storage = window.sessionStorage;
    const probe = `${RELOAD_GUARD_KEY}:probe`;
    storage.setItem(probe, '1');
    storage.removeItem(probe);
    return storage;
  } catch {
    return null;
  }
}

const browserEnvironment: RecoveryEnvironment = {
  storage: sessionStorageOrNull,
  reload: () => window.location.reload(),
  now: () => Date.now(),
};

let reloading = false;

/** Идёт перезагрузка за новой версией: незавершённые загрузки ждут её, а не показывают ошибку. */
export function isReloadingForNewVersion(): boolean {
  return reloading;
}

/**
 * Перезагружает страницу за новой версией, если это первая попытка в окне защиты.
 * Возвращает `true`, если перезагрузка запущена (или уже идёт).
 */
export function tryReloadForNewVersion(environment: RecoveryEnvironment = browserEnvironment): boolean {
  if (reloading) {
    return true;
  }
  const storage = environment.storage();
  if (storage === null) {
    return false;
  }
  const now = environment.now();
  // Технический признак времени (целое число миллисекунд), не бизнес-значение.
  const previous = Number.parseInt(storage.getItem(RELOAD_GUARD_KEY) ?? '', 10);
  if (Number.isFinite(previous) && previous > 0 && now - previous < RELOAD_GUARD_WINDOW_MS) {
    return false;
  }
  try {
    storage.setItem(RELOAD_GUARD_KEY, String(now));
  } catch {
    return false;
  }
  reloading = true;
  environment.reload();
  return true;
}

/** Раздел загрузился: следующая ошибка chunk снова может перезагрузить страницу один раз. */
export function clearReloadGuard(environment: RecoveryEnvironment = browserEnvironment): void {
  try {
    environment.storage()?.removeItem(RELOAD_GUARD_KEY);
  } catch {
    // Хранилище недоступно — признака и не было.
  }
}

/**
 * Официальный механизм Vite: событие `vite:preloadError` при сбое динамического импорта или
 * предзагрузки его зависимостей. `preventDefault()` — только если перезагрузка запущена;
 * иначе ошибка идёт дальше и показывается границей ошибок раздела.
 */
export function installChunkRecovery(
  target: Pick<Window, 'addEventListener'> = window,
  environment: RecoveryEnvironment = browserEnvironment,
): void {
  target.addEventListener('vite:preloadError', (event) => {
    if (tryReloadForNewVersion(environment)) {
      event.preventDefault();
    }
  });
}

/** Для тестов: сброс состояния модуля между сценариями. */
export function resetChunkRecoveryForTests(): void {
  reloading = false;
}

/**
 * Ленивая страница с учётом восстановления. Если Vite подавил ошибку ради перезагрузки,
 * `import()` вернёт `undefined` — тогда ждём перезагрузку, а не показываем ошибку.
 */
export function lazyPage<Module>(
  loader: () => Promise<Module | undefined>,
  pick: (module: Module) => ComponentType,
  environment: RecoveryEnvironment = browserEnvironment,
): LazyExoticComponent<ComponentType> {
  return lazy(async () => {
    const module = await loader();
    if (module === undefined) {
      if (isReloadingForNewVersion()) {
        return new Promise<never>(() => {});
      }
      throw new Error('Не удалось загрузить раздел приложения');
    }
    clearReloadGuard(environment);
    return { default: pick(module) };
  });
}
