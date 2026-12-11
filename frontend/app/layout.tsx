import type { Metadata } from 'next';
import './globals.css';
export const metadata: Metadata = { title: 'MarginOS | Expiry-Aware Milk Pricing', description: 'Transparent milk pricing and batch revenue scenarios with a verified single-commodity evidence trail.' };
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en" suppressHydrationWarning><body>{children}</body></html>;
}
