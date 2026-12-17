import type { Metadata } from 'next';
import './globals.css';
import './chat.css';

export const metadata: Metadata = { title: 'DealMind AI · Revenue intelligence', description: 'Memory powered revenue intelligence for modern sales teams.' };

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}
