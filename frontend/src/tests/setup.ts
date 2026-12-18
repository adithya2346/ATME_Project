import '@testing-library/jest-dom/vitest';
import { cleanup } from '@testing-library/react';
import { afterEach } from 'vitest';
afterEach(cleanup);

// jsdom lacks the browser's native dialog API.
if (!HTMLDialogElement.prototype.showModal) {
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
  window.addEventListener("keydown", e => {
    if (e.key === "Escape") document.querySelector<HTMLDialogElement>("dialog[open]")?.close();
  });
}
