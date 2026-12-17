import { fireEvent, render, screen } from '@testing-library/react';
import { lazy, type ReactElement } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ROUTE_MESSAGES, RouteBoundary } from './RouteBoundary';

afterEach(() => {
  vi.restoreAllMocks();
});

describe('RouteBoundary', () => {
  it('пока загружается раздел — индикатор, затем страница', async () => {
    let resolve: (value: { default: () => ReactElement }) => void = () => {};
    const Page = lazy(
      () => new Promise<{ default: () => ReactElement }>((done) => (resolve = done)),
    );
    render(
      <RouteBoundary>
        <Page />
      </RouteBoundary>,
    );

    expect(await screen.findByLabelText(ROUTE_MESSAGES.loading)).toBeInTheDocument();
    resolve({ default: () => <p>Раздел загружен</p> });
    expect(await screen.findByText('Раздел загружен')).toBeInTheDocument();
  });

  it('ошибка загрузки — понятное сообщение и обновление страницы по кнопке, без цикла', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {});
    const onReload = vi.fn();
    const Broken = lazy(() => Promise.reject(new Error('chunk 404')));
    render(
      <RouteBoundary onReload={onReload}>
        <Broken />
      </RouteBoundary>,
    );

    expect(await screen.findByText(ROUTE_MESSAGES.failedTitle)).toBeInTheDocument();
    expect(screen.getByText(ROUTE_MESSAGES.failedHint)).toBeInTheDocument();
    expect(onReload).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: ROUTE_MESSAGES.reload }));
    expect(onReload).toHaveBeenCalledTimes(1);
  });
});
