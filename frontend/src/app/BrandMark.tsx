// Modified for the Nova BI demo edition. See NOTICE.
/** Логотип Nova Industries с текстовой заменой. */
import { Flex, Typography } from 'antd';
import { useState } from 'react';

import { BRAND } from '../theme';

export const LOGO_URL = '/brand/nova.svg';

/** Доля видимого знака в полном изображении — измерена по альфа-каналу файла. */
const CONTENT_HEIGHT_RATIO = 1;
const CONTENT_ASPECT = 1;

interface BrandMarkProps {
  /** Высота видимой части знака, px. */
  size?: number;
  /** Вторая строка под названием. */
  subtitle?: string | null;
  titleLevel?: 1 | 2 | 3 | 4 | 5;
}

function FallbackMark({ size }: { size: number }) {
  return (
    <span
      aria-hidden="true"
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        justifyContent: 'center',
        height: size,
        minWidth: size * 1.6,
        padding: `0 ${Math.round(size * 0.28)}px`,
        borderRadius: 6,
        border: `2px solid ${BRAND.deepBlue}`,
        color: BRAND.red,
        fontWeight: 700,
        letterSpacing: '0.04em',
        fontSize: Math.round(size * 0.42),
        lineHeight: 1,
      }}
    >
      Nova
    </span>
  );
}

export function BrandMark({
  size = 30,
  subtitle = 'Управленческая аналитика',
  titleLevel = 5,
}: BrandMarkProps) {
  const [logoFailed, setLogoFailed] = useState(false);
  const boxWidth = Math.round(size * CONTENT_ASPECT);
  const imageHeight = Math.round(size / CONTENT_HEIGHT_RATIO);

  return (
    <Flex align="center" gap={12}>
      {logoFailed ? (
        <FallbackMark size={size} />
      ) : (
        <span
          style={{
            position: 'relative',
            display: 'block',
            width: boxWidth,
            height: size,
            overflow: 'hidden',
            flex: '0 0 auto',
          }}
        >
          <img
            src={LOGO_URL}
            alt="Nova"
            style={{
              position: 'absolute',
              top: '50%',
              left: '50%',
              transform: 'translate(-50%, -50%)',
              height: imageHeight,
              width: 'auto',
              maxWidth: 'none',
              display: 'block',
            }}
            onError={() => setLogoFailed(true)}
          />
        </span>
      )}
      <Flex vertical gap={0} style={{ lineHeight: 1.2 }}>
        <Typography.Title level={titleLevel} style={{ margin: 0, whiteSpace: 'nowrap' }}>
          Nova BI
        </Typography.Title>
        {subtitle && (
          <Typography.Text type="secondary" style={{ fontSize: 12, whiteSpace: 'nowrap' }}>
            {subtitle}
          </Typography.Text>
        )}
      </Flex>
    </Flex>
  );
}
