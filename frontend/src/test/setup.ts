import '@testing-library/jest-dom/vitest';

import { cleanup, configure } from '@testing-library/react';
import { createElement } from 'react';
import { afterEach, vi } from 'vitest';

// Тесты идут параллельно, и на загруженной машине отрисовка страницы в jsdom занимает больше
// секунды — стандартного ожидания Testing Library. Ждём дольше: это про скорость машины, а не
// про поведение приложения, и «не успели» не должно выглядеть как «не работает». Бюджет теста
// поднимаем вместе с ожиданием: при стандартных 5 с тест обрывался бы ровно на его пределе.
configure({ asyncUtilTimeout: 5_000 });
vi.setConfig({ testTimeout: 15_000 });

afterEach(() => {
  cleanup();
  window.history.replaceState(null, '', '/');
});

// ECharts рисует на canvas, которого нет в jsdom. Графики проверяются через построители
// опций (`build*Option`), а в тестах страницы вместо холста — доступный заменитель.
vi.mock('../components/charts/EChart', () => ({
  EChart: ({ ariaLabel }: { ariaLabel: string }) =>
    createElement('div', { role: 'img', 'aria-label': ariaLabel }),
}));

// Сетка и адаптивные компоненты antd используют matchMedia и ResizeObserver.
Object.defineProperty(window, 'matchMedia', {
  writable: true,
  value: (query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addListener: () => undefined,
    removeListener: () => undefined,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    dispatchEvent: () => false,
  }),
});

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
Object.defineProperty(window, 'ResizeObserver', { writable: true, value: ResizeObserverStub });

// jsdom не поддерживает getComputedStyle для псевдоэлементов, которые запрашивает antd.
const computedStyle = window.getComputedStyle.bind(window);
window.getComputedStyle = (element: Element) => computedStyle(element);
