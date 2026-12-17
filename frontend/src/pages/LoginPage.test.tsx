// Modified for the Nova BI demo edition. See NOTICE.
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import App from '../App';
import { ApiError } from '../api/client';
import type { AuthApi } from '../auth/AuthProvider';
import { AUTH_MESSAGES } from '../auth/messages';
import { fakeAuthApi, invalidCode, jsonResponse, stubApi } from '../test/auth';
import { dashboardPeriodCatalog, ytdDashboard } from '../test/fixtures/dashboard';

function renderLogin(api: Partial<AuthApi> = {}) {
  window.history.replaceState(null, '', '/login');
  stubApi({
    'GET /api/v1/periods': () => jsonResponse(dashboardPeriodCatalog),
    'GET /api/v1/dashboard?year=2026': () => jsonResponse(ytdDashboard),
  });
  const authApi = fakeAuthApi(api);
  render(<App authApi={authApi} />);
  return authApi;
}

async function submitEmail(value: string) {
  fireEvent.change(await screen.findByLabelText('Email'), { target: { value } });
  fireEvent.click(screen.getByRole('button', { name: 'Получить код' }));
}

async function codeInput() {
  return (await screen.findByLabelText('Код из письма')) as HTMLInputElement;
}

afterEach(async () => {
  cleanup();
  if (vi.isFakeTimers()) await vi.runOnlyPendingTimersAsync();
  vi.useRealTimers();
  // Form.Item откладывает очистку ошибок на 10 мс даже после unmount.
  // Дожидаемся этих обновлений до уничтожения jsdom, не игнорируя ошибки Vitest.
  await act(async () => { await new Promise<void>((resolve) => setTimeout(resolve, 30)); });
  vi.unstubAllGlobals();
});

describe('LoginPage: email', () => {
  it('global mail outage: safe Alert, loading cleared, email retained and retry succeeds', async () => {
    const requestCode = vi.fn()
      .mockRejectedValueOnce(new ApiError('domain', { code: 'MAIL_UNAVAILABLE', status: 503 }))
      .mockResolvedValueOnce(undefined);
    renderLogin({ requestCode });
    await submitEmail('user@nova.test');
    expect(await screen.findByText(AUTH_MESSAGES.mailUnavailable)).toBeInTheDocument();
    expect(screen.getByText('Сервис временно недоступен')).toBeInTheDocument();
    expect(screen.getByLabelText('Email')).toHaveValue('user@nova.test');
    const button = screen.getByRole('button', { name: /Получить код/ });
    expect(button).toBeEnabled();
    await waitFor(() => expect(button).not.toHaveClass('ant-btn-loading'));
    expect(screen.queryByRole('timer')).not.toBeInTheDocument();
    fireEvent.click(button);
    expect(await screen.findByText('Введите код из письма')).toBeInTheDocument();
    expect(requestCode).toHaveBeenCalledTimes(2);
    expect(screen.queryByText(AUTH_MESSAGES.mailUnavailable)).not.toBeInTheDocument();
    expect(screen.getByRole('timer')).toBeInTheDocument();
  });
  it('E. корректный email → шаг кода; запрос с нормализованным адресом', async () => {
    const api = renderLogin();
    await submitEmail('  User@NOVA.test ');

    expect(await screen.findByText('Введите код из письма')).toBeInTheDocument();
    expect(api.requestCode).toHaveBeenCalledWith('user@nova.test');
    expect(screen.getByText('user@nova.test')).toBeInTheDocument();
  });

  it('F.1. 429 от Nginx → сообщение о частоте запросов, повторный запрос не уходит', async () => {
    const api = renderLogin({
      requestCode: vi.fn().mockRejectedValue(
        new ApiError('domain', { code: 'RATE_LIMITED', status: 429 }),
      ),
    });
    await submitEmail('user@nova.test');

    expect(await screen.findByText(AUTH_MESSAGES.rateLimited)).toBeInTheDocument();
    expect(api.requestCode).toHaveBeenCalledTimes(1);
    expect(screen.queryByLabelText('Код из письма')).not.toBeInTheDocument();
  });

  it('F. после 202 — одинаковый нейтральный текст, без признаков существования аккаунта', async () => {
    renderLogin();
    await submitEmail('user@nova.test');

    expect(
      await screen.findByText('Если адрес зарегистрирован в системе, код отправлен на указанную почту.'),
    ).toBeInTheDocument();
    expect(screen.queryByText(/найден|не существует|нет такого|заблокир|неактив/i)).not.toBeInTheDocument();
  });

  it.each([
    ['user@example.com', 'Вход доступен только для адресов в доменах demo.test, nova.test, team.test'],
    ['user@nova.test.evil.com', 'Вход доступен только для адресов в доменах demo.test, nova.test, team.test'],
    ['user@evilnova.test', 'Вход доступен только для адресов в доменах demo.test, nova.test, team.test'],
    ['not-an-email', 'Введите корректный email'],
    ['', 'Введите email'],
  ])('G/H. %j отклоняется до запроса', async (email, message) => {
    const api = renderLogin();
    await submitEmail(email);

    expect(await screen.findByText(message)).toBeInTheDocument();
    expect(api.requestCode).not.toHaveBeenCalled();
    expect(screen.queryByLabelText('Код из письма')).not.toBeInTheDocument();
  });

  it('двойной клик «Получить код» — один запрос', async () => {
    let finish: () => void = () => undefined;
    const requestCode = vi.fn(() => new Promise<void>((resolve) => (finish = resolve)));
    renderLogin({ requestCode });
    fireEvent.change(await screen.findByLabelText('Email'), { target: { value: 'user@nova.test' } });

    const button = screen.getByRole('button', { name: 'Получить код' });
    fireEvent.click(button);
    fireEvent.click(button);
    await act(async () => finish());

    await codeInput();
    expect(requestCode).toHaveBeenCalledTimes(1);
  });

  it.each([
    [new ApiError('network'), AUTH_MESSAGES.network],
    [new ApiError('http', { status: 503 }), AUTH_MESSAGES.unavailable],
    [new ApiError('domain', { code: 'INTERNAL_ERROR', status: 500 }), AUTH_MESSAGES.unavailable],
  ])('ошибка запроса кода %s — понятный текст, шаг email остаётся', async (error, message) => {
    renderLogin({ requestCode: vi.fn(async () => Promise.reject(error)) });
    await submitEmail('user@nova.test');

    expect(await screen.findByText(message)).toBeInTheDocument();
    expect(screen.getByLabelText('Email')).toBeInTheDocument();
    expect(screen.queryByText(/INTERNAL_ERROR|503|500/)).not.toBeInTheDocument();
  });
});

describe('LoginPage: код', () => {
  it('I. поле кода: только цифры, не больше шести, «Войти» — при полном коде', async () => {
    renderLogin();
    await submitEmail('user@nova.test');
    const input = await codeInput();

    expect(input).toHaveAttribute('inputmode', 'numeric');
    expect(input).toHaveAttribute('autocomplete', 'one-time-code');
    expect(input).toHaveAttribute('maxlength', '6');
    expect(document.querySelector('input[type="password"]')).toBeNull();

    fireEvent.change(input, { target: { value: '12a3b' } });
    expect(input.value).toBe('123');
    expect(screen.getByRole('button', { name: 'Войти' })).toBeDisabled();

    fireEvent.change(input, { target: { value: '12345678' } });
    expect(input.value).toBe('123456');
    expect(screen.getByRole('button', { name: 'Войти' })).toBeEnabled();
  });

  it('J. INVALID_OR_EXPIRED_CODE → одно сообщение, поле очищено, без технических деталей', async () => {
    const api = renderLogin({ verifyCode: vi.fn(async () => Promise.reject(invalidCode())) });
    await submitEmail('user@nova.test');
    fireEvent.change(await codeInput(), { target: { value: '000000' } });
    fireEvent.click(screen.getByRole('button', { name: 'Войти' }));

    expect(await screen.findByText('Код неверный или срок его действия истёк')).toBeInTheDocument();
    expect((await codeInput()).value).toBe('');
    expect(screen.queryByText(/INVALID_OR_EXPIRED_CODE|401|expired|attempt/i)).not.toBeInTheDocument();
    expect(api.verifyCode).toHaveBeenCalledTimes(1);
  });

  it('двойной клик «Войти» — один verify-code', async () => {
    let finish: () => void = () => undefined;
    const verifyCode = vi.fn(
      () => new Promise<never>((_, reject) => (finish = () => reject(invalidCode()))),
    );
    renderLogin({ verifyCode });
    await submitEmail('user@nova.test');
    fireEvent.change(await codeInput(), { target: { value: '123456' } });

    const button = screen.getByRole('button', { name: 'Войти' });
    fireEvent.click(button);
    fireEvent.click(button);
    await act(async () => finish());

    expect(verifyCode).toHaveBeenCalledTimes(1);
  });

  it('S. отсчёт повторной отправки — только подсказка; после паузы можно запросить снова', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const api = renderLogin();
    await submitEmail('user@nova.test');

    expect(await screen.findByText('Отправить код повторно через 01:00')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Отправить код повторно' })).not.toBeInTheDocument();

    act(() => vi.advanceTimersByTime(1000));
    expect(screen.getByText('Отправить код повторно через 00:59')).toBeInTheDocument();

    act(() => vi.advanceTimersByTime(59_000));
    fireEvent.change(await codeInput(), { target: { value: '12' } });
    fireEvent.click(await screen.findByRole('button', { name: 'Отправить код повторно' }));

    await waitFor(() => expect(api.requestCode).toHaveBeenCalledTimes(2));
    expect(await screen.findByText('Отправить код повторно через 01:00')).toBeInTheDocument();
    expect(screen.getByText(AUTH_MESSAGES.codeSent)).toBeInTheDocument();
    expect((await codeInput()).value).toBe('');
    expect(screen.queryByText(/в час|осталось попыток|запросов/i)).not.toBeInTheDocument();
  });

  it('T. «Изменить email» → шаг email; код и ошибка очищены, запроса нет', async () => {
    const api = renderLogin({ verifyCode: vi.fn(async () => Promise.reject(invalidCode())) });
    await submitEmail('user@nova.test');
    fireEvent.change(await codeInput(), { target: { value: '000000' } });
    fireEvent.click(screen.getByRole('button', { name: 'Войти' }));
    await screen.findByText('Код неверный или срок его действия истёк');
    fireEvent.change(await codeInput(), { target: { value: '123' } });

    fireEvent.click(screen.getByRole('button', { name: 'Изменить email' }));

    const email = (await screen.findByLabelText('Email')) as HTMLInputElement;
    expect(email.value).toBe('user@nova.test');
    expect(screen.queryByLabelText('Код из письма')).not.toBeInTheDocument();
    expect(screen.queryByText('Код неверный или срок его действия истёк')).not.toBeInTheDocument();
    expect(api.requestCode).toHaveBeenCalledTimes(1);

    fireEvent.change(email, { target: { value: 'other@team.test' } });
    fireEvent.click(screen.getByRole('button', { name: 'Получить код' }));
    expect((await codeInput()).value).toBe('');
    expect(api.requestCode).toHaveBeenLastCalledWith('other@team.test');
  });
});
