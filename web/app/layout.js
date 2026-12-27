import './globals.css';

export const metadata = {
  title: 'Meesho AI Manager',
  description: 'AI-powered seller manager',
  appleWebApp: { capable: true, title: 'Meesho AI', statusBarStyle: 'default' },
};

export const viewport = {
  width: 'device-width',
  initialScale: 1,
  viewportFit: 'cover',
  themeColor: '#ffffff',
};

export default function RootLayout({ children }) {
  return (
    <html lang='en'>
      <body>{children}</body>
    </html>
  );
}