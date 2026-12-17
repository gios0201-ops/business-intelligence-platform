/**
 * Сохранение уже полученного файла. Загрузка идёт через API-клиент (сессия — cookie backend),
 * поэтому браузеру отдаётся готовый Blob по временной локальной ссылке, а не прямой адрес API.
 */

import type { DownloadedFile } from '../api/client';

export function saveFile(blob: Blob, fileName: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = fileName;
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

/** Имя файла задаёт backend заголовком `Content-Disposition`; запасное — на случай его отсутствия. */
export function saveDownloadedFile(file: DownloadedFile, fallbackName: string): void {
  saveFile(file.blob, file.fileName ?? fallbackName);
}
