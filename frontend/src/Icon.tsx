// Small line symbols pair with text or accessible button names.
const paths = {
  truck: 'M2 5h12v12H8m-4 0H2V5m12 4h5l3 4v4h-2m-4 0h-2M8 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0Zm12 0a2 2 0 1 1-4 0 2 2 0 1 1 4 0Z',
  identity: 'M15 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM3 21v-2a6 6 0 0 1 6-6h3q3 0 5 3m3-5v5m0 3h.01',
  code: 'm8 6-6 6 6 6m8-12 6 6-6 6m-3-15-2 18',
  server: 'M3 3h18v7H3zM3 14h18v7H3zM7 6.5h1M7 17.5h1',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 7v5l3 2',
  policy: 'M12 6Q7 2 2 5v14q5-3 10 1 5-4 10-1V5Q17 2 12 6v14',
  shield: 'M12 2 3 6v5q1 7 9 11 8-4 9-11V6ZM12 8v4m0 4h.01',
  send: 'M3 3l18 9-18 9 3-9Zm3 9h15',
  search: 'M16 10a6 6 0 1 1-12 0 6 6 0 0 1 12 0Zm-1.5 4.5L21 21',
  refresh: 'M20 10a8 8 0 0 0-14-4L3 9m0-5v5h5m-4 5a8 8 0 0 0 14 4l3-3m0 5v-5h-5',
  activity: 'M2 12h5l3-8 4 16 3-8h5',
  arrow: 'm6 9 6 6 6-6',
  external: 'M7 17 18 6M8 6h10v10',
}
export function Icon({name, size = 16}: {name: keyof typeof paths; size?: number}) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={paths[name]}/></svg>
}
