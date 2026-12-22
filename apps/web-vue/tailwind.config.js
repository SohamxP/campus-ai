import preset, { content } from 'frappe-ui/tailwind'

/** @type {import('tailwindcss').Config} */
export default {
  presets: [preset],
  darkMode: ['selector', '[data-theme="dark"]'],
  content: [...content, './index.html', './src/**/*.{vue,js,ts}'],
}
