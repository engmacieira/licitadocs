import type { ReactNode } from 'react';
import { vi } from 'vitest';

export const PDFDownloadLink = ({ children }: { children: (state: { loading: boolean }) => ReactNode }) => children({ loading: false });
export const PDFViewer = ({ children }: { children?: ReactNode }) => children;
export const Document = ({ children }: { children?: ReactNode }) => children;
export const Page = ({ children }: { children?: ReactNode }) => children;
export const Text = ({ children }: { children?: ReactNode }) => children;
export const View = ({ children }: { children?: ReactNode }) => children;
export const StyleSheet = { create: <T extends Record<string, unknown>>(s: T): T => s };
export const Font = { register: vi.fn() };

export default {
    PDFDownloadLink,
    PDFViewer,
    Document,
    Page,
    Text,
    View,
    StyleSheet,
    Font
};
