// Modified for the Nova BI demo edition. See NOTICE.
import { Alert, Button, Card, Flex, Form, Input, Typography, theme } from 'antd';
import { useRef, useState, type FormEvent } from 'react';

import { toAuthSession } from '../api/auth';
import { ApiError, postJson } from '../api/client';
import { BrandMark } from '../app/BrandMark';
import { useAuth } from '../auth/AuthProvider';
import { ALLOWED_EMAIL_DOMAINS, checkLoginEmail } from '../auth/emailPolicy';
import { AUTH_MESSAGES, authErrorMessage } from '../auth/messages';
import { isCompleteOtp, OTP_LENGTH, sanitizeOtpInput } from '../auth/otp';
import { formatCountdown, useCountdown } from '../auth/useCountdown';
import { BRAND } from '../theme';

/** Пауза backend между запросами кода (AUTH_OTP_RESEND_COOLDOWN_SECONDS). Здесь — только для отсчёта. */
export const RESEND_COOLDOWN_SECONDS = 60;

const EMAIL_ERRORS = {
  empty: 'Введите email',
  format: 'Введите корректный email',
  domain: `Вход доступен только для адресов в доменах ${ALLOWED_EMAIL_DOMAINS.join(', ')}`,
} as const;

type Step = 'email' | 'code';

function asApiError(reason: unknown): ApiError {
  return reason instanceof ApiError ? reason : new ApiError('network');
}

/**
 * Вход: email → одноразовый код. Паролей и регистрации нет. После запроса кода текст одинаков
 * для любого адреса: frontend не пытается узнать, есть ли такой пользователь.
 */
export function LoginPage({ notice }: { notice?: string }) {
  const { token } = theme.useToken();
  const { api, signIn } = useAuth();
  const countdown = useCountdown();

  const [step, setStep] = useState<Step>('email');
  const [emailInput, setEmailInput] = useState('');
  const [email, setEmail] = useState('');
  const [emailError, setEmailError] = useState<string | null>(null);
  const [code, setCode] = useState('');
  const [codeError, setCodeError] = useState<string | null>(null);
  const [requestError, setRequestError] = useState<string | null>(null);
  const [requesting, setRequesting] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const inFlight = useRef(false);
  const codeInput = useRef<HTMLInputElement>(null);

  async function openDemo() {
    if (inFlight.current) return;
    inFlight.current = true;
    setRequesting(true);
    setRequestError(null);
    try {
      signIn(toAuthSession(await postJson<unknown>('/api/v1/auth/demo', {})));
    } catch {
      setRequestError('Демо недоступно. Проверьте запуск локальной базы Nova BI.');
    } finally {
      inFlight.current = false;
      setRequesting(false);
    }
  }

  async function sendCode(address: string): Promise<boolean> {
    if (inFlight.current) {
      return false;
    }
    inFlight.current = true;
    setRequesting(true);
    setRequestError(null);
    try {
      await api.requestCode(address);
      countdown.start(RESEND_COOLDOWN_SECONDS);
      return true;
    } catch (reason: unknown) {
      setRequestError(authErrorMessage(asApiError(reason)));
      return false;
    } finally {
      inFlight.current = false;
      setRequesting(false);
    }
  }

  async function onEmailSubmit(event?: FormEvent) {
    event?.preventDefault();
    const checked = checkLoginEmail(emailInput);
    if (!checked.ok) {
      setEmailError(EMAIL_ERRORS[checked.reason]);
      return;
    }
    setEmailError(null);
    if (await sendCode(checked.email)) {
      setEmail(checked.email);
      setCode('');
      setCodeError(null);
      setStep('code');
    }
  }

  async function onResend() {
    if (countdown.remaining > 0) {
      return;
    }
    if (await sendCode(email)) {
      setCode('');
      setCodeError(null);
    }
  }

  async function onCodeSubmit(event?: FormEvent) {
    event?.preventDefault();
    if (!isCompleteOtp(code) || inFlight.current) {
      return;
    }
    inFlight.current = true;
    setVerifying(true);
    setCodeError(null);
    try {
      const session = await api.verifyCode(email, code);
      // Код больше не нужен: не оставляем его в состоянии даже на время перехода.
      setCode('');
      signIn(session);
    } catch (reason: unknown) {
      setCode('');
      setCodeError(authErrorMessage(asApiError(reason)));
      setVerifying(false);
      codeInput.current?.focus();
    } finally {
      inFlight.current = false;
    }
  }

  function onChangeEmail() {
    setStep('email');
    setCode('');
    setCodeError(null);
    setRequestError(null);
    countdown.reset();
  }

  return (
    <Flex
      component="main"
      align="center"
      justify="center"
      style={{
        minHeight: '100vh',
        padding: token.paddingLG,
        boxSizing: 'border-box',
        // Фон экрана входа.
        background: `radial-gradient(900px 480px at 12% -10%, rgba(19, 171, 167, 0.18), transparent 60%),
          radial-gradient(900px 520px at 100% 110%, rgba(38, 51, 108, 0.16), transparent 60%),
          ${BRAND.layout}`,
        fontFamily: token.fontFamily,
      }}
    >
      <Card
        style={{
          width: '100%',
          maxWidth: 420,
          boxShadow: '0 18px 48px rgba(22, 35, 61, 0.12)',
          borderColor: BRAND.border,
        }}
        styles={{ body: { padding: 28 } }}
      >
        <Flex vertical gap="middle">
          <Flex vertical gap="small">
            <BrandMark size={40} titleLevel={3} subtitle="Управленческая аналитика" />
            <Typography.Text type="secondary">Вход в систему</Typography.Text>
          </Flex>

          {import.meta.env.VITE_DEMO_MODE === 'true' && step === 'email' && (
            <Flex vertical gap="small">
              <Typography.Text strong>Nova Industries · 2024–2026</Typography.Text>
              <Typography.Text type="secondary">
                Данные вымышлены. Отчёты и Excel доступны без регистрации.
              </Typography.Text>
              <Button size="large" type="primary" loading={requesting} onClick={openDemo}>
                Попробовать демоверсию
              </Button>
              <Typography.Text type="secondary">Вход по коду для сотрудников</Typography.Text>
            </Flex>
          )}
          {notice && step === 'email' && <Alert type="info" showIcon title={notice} />}
          {requestError && <Alert type="error" showIcon
            title={requestError === AUTH_MESSAGES.mailUnavailable ? 'Сервис временно недоступен' : requestError}
            description={requestError === AUTH_MESSAGES.mailUnavailable ? requestError : undefined}
          />}

          {step === 'email' ? (
            <Form layout="vertical" component="div" requiredMark={false}>
              <form onSubmit={onEmailSubmit} noValidate aria-label="Запрос кода">
                <Form.Item
                  label="Email"
                  htmlFor="login-email"
                  validateStatus={emailError ? 'error' : undefined}
                  help={emailError ?? undefined}
                >
                  <Input
                    id="login-email"
                    size="large"
                    value={emailInput}
                    onChange={(event) => setEmailInput(event.target.value)}
                    inputMode="email"
                    autoComplete="email"
                    autoCapitalize="none"
                    spellCheck={false}
                    autoFocus
                    disabled={requesting}
                  />
                </Form.Item>
                <Button type="primary" htmlType="submit" size="large" block loading={requesting}>
                  Получить код
                </Button>
              </form>
            </Form>
          ) : (
            <Form layout="vertical" component="div" requiredMark={false}>
              <form onSubmit={onCodeSubmit} noValidate aria-label="Ввод кода">
                <Flex vertical gap="middle">
                  <Alert type="success" showIcon title={AUTH_MESSAGES.codeSent} />
                  <div>
                    <Typography.Text strong>Введите код из письма</Typography.Text>
                    <br />
                    <Typography.Text type="secondary" style={{ wordBreak: 'break-all' }}>
                      {email}
                    </Typography.Text>
                  </div>
                  <Form.Item
                    label="Код из письма"
                    htmlFor="login-code"
                    validateStatus={codeError ? 'error' : undefined}
                    help={codeError ?? undefined}
                    style={{ marginBottom: 0 }}
                  >
                    <Input
                      id="login-code"
                      ref={(element) => {
                        codeInput.current = element?.input ?? null;
                      }}
                      size="large"
                      value={code}
                      onChange={(event) => setCode(sanitizeOtpInput(event.target.value))}
                      inputMode="numeric"
                      autoComplete="one-time-code"
                      pattern="[0-9]*"
                      maxLength={OTP_LENGTH}
                      placeholder="000000"
                      autoFocus
                      disabled={verifying}
                      style={{ letterSpacing: '0.4em', fontVariantNumeric: 'tabular-nums' }}
                    />
                  </Form.Item>
                  <Button
                    type="primary"
                    htmlType="submit"
                    size="large"
                    block
                    loading={verifying}
                    disabled={!isCompleteOtp(code)}
                  >
                    Войти
                  </Button>
                  <Flex wrap justify="space-between" gap="small">
                    {countdown.remaining > 0 ? (
                      <Typography.Text type="secondary" role="timer">
                        Отправить код повторно через {formatCountdown(countdown.remaining)}
                      </Typography.Text>
                    ) : (
                      <Button
                        type="link"
                        style={{ padding: 0 }}
                        onClick={onResend}
                        loading={requesting}
                        disabled={verifying}
                      >
                        Отправить код повторно
                      </Button>
                    )}
                    <Button
                      type="link"
                      style={{ padding: 0 }}
                      onClick={onChangeEmail}
                      disabled={verifying || requesting}
                    >
                      Изменить email
                    </Button>
                  </Flex>
                </Flex>
              </form>
            </Form>
          )}
        </Flex>
      </Card>
    </Flex>
  );
}
