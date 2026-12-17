import { Alert, Flex, Input, Modal, Typography } from 'antd';
import { useState } from 'react';

import { deleteUser } from '../../api/adminUsers';
import { ApiError } from '../../api/client';
import type { AdminUser } from '../../api/types';
import { adminErrorMessage } from './messages';

interface DeleteUserDialogProps {
  open: boolean;
  user: AdminUser | null;
  onClose: () => void;
  /** Пользователь удалён: список перечитывается вызывающим. */
  onDeleted: (user: AdminUser) => void;
  onAccessError: (error: ApiError) => void;
}

function asApiError(reason: unknown): ApiError {
  return reason instanceof ApiError ? reason : new ApiError('network');
}

/**
 * Полное удаление пользователя (2.5G): необратимая операция, поэтому подтверждение —
 * не кнопка «Да», а ввод адреса удаляемого. Тот же адрес проверяет backend.
 */
export function DeleteUserDialog({
  open,
  user,
  onClose,
  onDeleted,
  onAccessError,
}: DeleteUserDialogProps) {
  const [confirmation, setConfirmation] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  const matches =
    user !== null && confirmation.trim().toLocaleLowerCase() === user.email.toLocaleLowerCase();

  function close() {
    setConfirmation('');
    setError(null);
    setBusy(false);
    onClose();
  }

  async function submit() {
    if (user === null || !matches) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await deleteUser(user.id, confirmation.trim());
      setConfirmation('');
      setBusy(false);
      onDeleted(user);
    } catch (reason: unknown) {
      const apiError = asApiError(reason);
      setBusy(false);
      setError(apiError);
      onAccessError(apiError);
    }
  }

  return (
    <Modal
      open={open}
      onCancel={close}
      onOk={() => void submit()}
      title="Удалить пользователя?"
      okText="Удалить пользователя"
      okButtonProps={{ danger: true, disabled: !matches, loading: busy }}
      cancelText="Отмена"
      destroyOnHidden
    >
      <Flex vertical gap="small">
        <Typography.Paragraph style={{ margin: 0 }}>
          Пользователь будет полностью удалён из системы. Вход станет невозможен. Исторические
          загрузки и аудит будут сохранены.
        </Typography.Paragraph>
        <Typography.Text>
          Для подтверждения введите адрес <Typography.Text strong>{user?.email}</Typography.Text>:
        </Typography.Text>
        <Input
          aria-label="Подтверждение удаления: email пользователя"
          value={confirmation}
          autoComplete="off"
          placeholder={user?.email}
          onChange={(event) => setConfirmation(event.target.value)}
          onPressEnter={() => void submit()}
        />
        {error && <Alert type="error" showIcon title={adminErrorMessage(error)} />}
      </Flex>
    </Modal>
  );
}
