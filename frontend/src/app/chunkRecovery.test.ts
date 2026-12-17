import { afterEach, describe, expect, it, vi } from 'vitest';

import {
  clearReloadGuard,
  installChunkRecovery,
  isReloadingForNewVersion,
  lazyPage,
  RELOAD_GUARD_KEY,
  RELOAD_GUARD_WINDOW_MS,
  resetChunkRecoveryForTests,
  tryReloadForNewVersion,
  type RecoveryEnvironment,
} from './chunkRecovery';

function memoryStorage(initial: Record<string, string> = {}) {
  const values = new Map(Object.entries(initial));
  return {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => void values.set(key, value),
    removeItem: (key: string) => void values.delete(key),
    values,
  };
}

function environment(storage: ReturnType<typeof memoryStorage> | null, now = 1_000_000) {
  const reload = vi.fn();
  const env: RecoveryEnvironment = { storage: () => storage, reload, now: () => now };
  return { env, reload };
}

afterEach(() => {
  resetChunkRecoveryForTests();
});

describe('перезагрузка за новой версией при устаревшем chunk', () => {
  it('первая ошибка → одна перезагрузка и отметка времени', () => {
    const storage = memoryStorage();
    const { env, reload } = environment(storage);

    expect(tryReloadForNewVersion(env)).toBe(true);
    expect(reload).toHaveBeenCalledTimes(1);
    expect(storage.values.get(RELOAD_GUARD_KEY)).toBe('1000000');
    expect(isReloadingForNewVersion()).toBe(true);
  });

  it('повторная ошибка на той же странице не запускает вторую перезагрузку', () => {
    const { env, reload } = environment(memoryStorage());

    tryReloadForNewVersion(env);
    expect(tryReloadForNewVersion(env)).toBe(true);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it('ошибка сразу после перезагрузки → без цикла: перезагрузки нет, раздел покажет ошибку', () => {
    const storage = memoryStorage({ [RELOAD_GUARD_KEY]: String(1_000_000 - 5_000) });
    const { env, reload } = environment(storage);

    expect(tryReloadForNewVersion(env)).toBe(false);
    expect(reload).not.toHaveBeenCalled();
  });

  it('после окна защиты новая ошибка снова может перезагрузить страницу один раз', () => {
    const storage = memoryStorage({
      [RELOAD_GUARD_KEY]: String(1_000_000 - RELOAD_GUARD_WINDOW_MS - 1),
    });
    const { env, reload } = environment(storage);

    expect(tryReloadForNewVersion(env)).toBe(true);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it('без sessionStorage автоматической перезагрузки нет', () => {
    const { env, reload } = environment(null);

    expect(tryReloadForNewVersion(env)).toBe(false);
    expect(reload).not.toHaveBeenCalled();
  });

  it('успешная загрузка раздела снимает отметку', () => {
    const storage = memoryStorage({ [RELOAD_GUARD_KEY]: '123' });

    clearReloadGuard(environment(storage).env);

    expect(storage.values.has(RELOAD_GUARD_KEY)).toBe(false);
  });
});

describe('событие vite:preloadError', () => {
  function dispatch(target: EventTarget) {
    const event = new Event('vite:preloadError', { cancelable: true });
    target.dispatchEvent(event);
    return event;
  }

  it('первая ошибка подавляется и перезагружает страницу', () => {
    const target = new EventTarget();
    const { env, reload } = environment(memoryStorage());
    installChunkRecovery(target as unknown as Window, env);

    expect(dispatch(target).defaultPrevented).toBe(true);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it('если перезагрузка уже не поможет, ошибка не подавляется', () => {
    const target = new EventTarget();
    const storage = memoryStorage({ [RELOAD_GUARD_KEY]: String(1_000_000 - 1_000) });
    const { env, reload } = environment(storage);
    installChunkRecovery(target as unknown as Window, env);

    expect(dispatch(target).defaultPrevented).toBe(false);
    expect(reload).not.toHaveBeenCalled();
  });
});

describe('lazyPage', () => {
  type LazyInternals = { _payload: { _result: () => Promise<{ default: unknown }> } };

  function loaderOf(component: unknown) {
    return (component as unknown as LazyInternals)._payload._result;
  }

  it('успешная загрузка возвращает компонент и снимает отметку', async () => {
    const storage = memoryStorage({ [RELOAD_GUARD_KEY]: '123' });
    const Page = () => null;
    const lazyComponent = lazyPage(
      async () => ({ Page }),
      (module) => module.Page,
      environment(storage).env,
    );

    await expect(loaderOf(lazyComponent)()).resolves.toEqual({ default: Page });
    expect(storage.values.has(RELOAD_GUARD_KEY)).toBe(false);
  });

  it('подавленная ошибка во время перезагрузки не превращается в ошибку раздела', async () => {
    const { env } = environment(memoryStorage());
    tryReloadForNewVersion(env);
    const lazyComponent = lazyPage(async () => undefined, () => () => null, env);

    const outcome = await Promise.race([
      loaderOf(lazyComponent)().then(() => 'resolved', () => 'rejected'),
      new Promise((resolve) => setTimeout(() => resolve('pending'), 20)),
    ]);
    expect(outcome).toBe('pending');
  });

  it('пустой модуль без перезагрузки — ошибка раздела', async () => {
    const lazyComponent = lazyPage(async () => undefined, () => () => null, environment(null).env);

    await expect(loaderOf(lazyComponent)()).rejects.toThrow('Не удалось загрузить раздел');
  });
});
