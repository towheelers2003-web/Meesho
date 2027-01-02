export default function manifest() {
  return {
    name: 'Meesho AI Manager',
    short_name: 'Meesho AI',
    description: 'Seller manager for catalog, stock, orders and profit',
    start_url: '/',
    display: 'standalone',
    background_color: '#ffffff',
    theme_color: '#7c3aed',
    icons: [{ src: '/icon.png', sizes: '512x512', type: 'image/png' }],
  };
}
