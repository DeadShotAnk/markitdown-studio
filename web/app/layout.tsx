import type { Metadata, Viewport } from 'next'
import { Plus_Jakarta_Sans, JetBrains_Mono } from 'next/font/google'
import './globals.css'

const sans = Plus_Jakarta_Sans({ subsets: ['latin'], variable: '--font-jakarta' })
const mono = JetBrains_Mono({ subsets: ['latin'], variable: '--font-jetbrains' })
export const metadata: Metadata = { title: 'MarkItDown Studio', description: 'A clean workspace for turning files and URLs into Markdown.' }
export const viewport: Viewport = { colorScheme: 'dark', themeColor: '#1E1F22' }
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en" className={`bg-background ${sans.variable} ${mono.variable}`}><body className="font-sans antialiased">{children}</body></html>
}
