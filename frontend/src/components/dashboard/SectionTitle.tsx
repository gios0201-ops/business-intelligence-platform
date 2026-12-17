/** Заголовок группы блоков Dashboard: цветная метка и название раздела. */
export function SectionTitle({ children, color }: { children: string; color: string }) {
  return (
    <h2 className="bi-section-title" style={{ color }}>
      <span style={{ color: '#16233d' }}>{children}</span>
    </h2>
  );
}
