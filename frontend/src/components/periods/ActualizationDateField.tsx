import { Alert, Flex, Input, Typography } from 'antd';

/**
 * Поле даты актуализации: на какую дату актуальны данные выбранных месяцев (2.5H).
 *
 * Дату вводит человек. Ни дата загрузки файла, ни сегодняшнее число, ни дата выката её не
 * подставляют: отметка говорит, когда данные считаются верными, а не когда их принесли.
 */
export function ActualizationDateField({
  value,
  onChange,
  idPrefix,
}: {
  value: string;
  onChange: (value: string) => void;
  idPrefix: string;
}) {
  return (
    <Flex vertical gap="small">
      <Typography.Text>
        На какую дату актуальны эти данные? Дату ставит администратор: она не выводится из
        даты загрузки файла и не меняется сама.
      </Typography.Text>
      <Input
        id={`${idPrefix}-actualization-date`}
        type="date"
        aria-label="Дата актуализации"
        style={{ maxWidth: 220 }}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
      {value === '' && (
        <Alert
          type="info"
          showIcon
          title="Без даты актуализировать нельзя"
          description="Пока дата не указана, период останется без отметки актуальности."
        />
      )}
    </Flex>
  );
}
