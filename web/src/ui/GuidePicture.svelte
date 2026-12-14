<script lang="ts">
  // The picture of each guide (lib/guides.ts): simple drawings made here, on their own light background so they read
  // the same in every theme and on paper. Each has a short text for screen readers.
  let { id }: { id: string } = $props()
  const ink = '#1c2530', blue = '#1f6fd0', soft = '#8a97a6', green = '#2e8b57', orange = '#d9822b', red = '#c0392b', bg = '#f4f5f7'
  const ALT: Record<string, string> = {
    mesh: 'Three radios on hills passing a message from one house to another.',
    first: 'A message with two check marks under it.',
    checkin: 'A person with a check mark: I am OK.',
    power: 'A house with its lights out, and a generator outside, away from the house.',
    battery: 'A battery charging from a plug.',
  }
</script>

<svg viewBox="0 0 320 160" role="img" aria-label={ALT[id] || ''} class="pic" xmlns="http://www.w3.org/2000/svg">
  <rect x="0" y="0" width="320" height="160" rx="14" fill={bg} />
  {#if id === 'mesh'}
    <path d="M0 140 Q60 70 120 130 Q180 60 240 125 Q280 95 320 130 V160 H0 Z" fill="#dfe7d8" />
    <!-- houses at each end -->
    <path d="M18 128 l18 -16 l18 16 v20 h-36 z" fill="#fff" stroke={ink} stroke-width="2" />
    <path d="M266 126 l18 -16 l18 16 v22 h-36 z" fill="#fff" stroke={ink} stroke-width="2" />
    <!-- three radios -->
    {#each [[62, 96], [160, 74], [238, 92]] as [x, y]}
      <rect x={x - 7} y={y - 4} width="14" height="22" rx="3" fill={blue} />
      <line x1={x + 3} y1={y - 4} x2={x + 3} y2={y - 18} stroke={ink} stroke-width="2.5" stroke-linecap="round" />
    {/each}
    <!-- the message hopping -->
    <path d="M40 112 Q48 96 58 92" fill="none" stroke={orange} stroke-width="2.5" stroke-dasharray="5 4" />
    <path d="M70 88 Q112 60 152 72" fill="none" stroke={orange} stroke-width="2.5" stroke-dasharray="5 4" />
    <path d="M168 72 Q204 66 230 86" fill="none" stroke={orange} stroke-width="2.5" stroke-dasharray="5 4" />
    <path d="M246 92 Q268 100 280 110" fill="none" stroke={orange} stroke-width="2.5" stroke-dasharray="5 4" />
    <rect x="128" y="22" width="64" height="26" rx="8" fill="#fff" stroke={ink} stroke-width="2" />
    <line x1="138" y1="31" x2="182" y2="31" stroke={soft} stroke-width="3" stroke-linecap="round" />
    <line x1="138" y1="39" x2="168" y2="39" stroke={soft} stroke-width="3" stroke-linecap="round" />
  {:else if id === 'first'}
    <rect x="70" y="28" width="180" height="70" rx="14" fill={blue} />
    <path d="M220 98 l14 16 l-2 -16 z" fill={blue} />
    <line x1="92" y1="52" x2="226" y2="52" stroke="#fff" stroke-width="5" stroke-linecap="round" />
    <line x1="92" y1="72" x2="190" y2="72" stroke="#fff" stroke-width="5" stroke-linecap="round" />
    <path d="M178 128 l8 8 l14 -16" fill="none" stroke={green} stroke-width="5" stroke-linecap="round" stroke-linejoin="round" />
    <path d="M196 128 l8 8 l14 -16" fill="none" stroke={green} stroke-width="5" stroke-linecap="round" stroke-linejoin="round" />
  {:else if id === 'checkin'}
    <circle cx="120" cy="52" r="20" fill="#fff" stroke={ink} stroke-width="3" />
    <path d="M86 140 q0 -50 34 -50 q34 0 34 50 z" fill={blue} />
    <circle cx="214" cy="80" r="40" fill={green} />
    <path d="M194 80 l14 14 l26 -28" fill="none" stroke="#fff" stroke-width="8" stroke-linecap="round" stroke-linejoin="round" />
  {:else if id === 'power'}
    <!-- the house, dark inside -->
    <path d="M40 80 l60 -46 l60 46 v62 h-120 z" fill="#fff" stroke={ink} stroke-width="3" />
    <rect x="64" y="94" width="28" height="24" fill="#3a4250" />
    <rect x="108" y="94" width="28" height="24" fill="#3a4250" />
    <path d="M100 52 l-10 16 h12 l-10 16" fill="none" stroke={orange} stroke-width="3" stroke-linecap="round" stroke-linejoin="round" />
    <line x1="84" y1="50" x2="118" y2="84" stroke={red} stroke-width="3.5" stroke-linecap="round" />
    <!-- a generator well outside, with distance shown -->
    <rect x="236" y="112" width="44" height="30" rx="4" fill={orange} stroke={ink} stroke-width="2" />
    <circle cx="250" cy="127" r="6" fill="#fff" stroke={ink} stroke-width="2" />
    <path d="M276 108 q6 -10 0 -20 q-6 -10 0 -20" fill="none" stroke={soft} stroke-width="2.5" />
    <line x1="168" y1="150" x2="228" y2="150" stroke={ink} stroke-width="2" />
    <path d="M168 150 l8 -5 v10 z M228 150 l-8 -5 v10 z" fill={ink} />
  {:else if id === 'battery'}
    <rect x="70" y="54" width="150" height="62" rx="10" fill="#fff" stroke={ink} stroke-width="4" />
    <rect x="220" y="72" width="12" height="26" rx="3" fill={ink} />
    <rect x="80" y="64" width="38" height="42" rx="4" fill={green} />
    <rect x="124" y="64" width="38" height="42" rx="4" fill={green} />
    <rect x="168" y="64" width="38" height="42" rx="4" fill="#cfe3d6" />
    <path d="M148 34 l-12 20 h14 l-12 20" fill="none" stroke={orange} stroke-width="4" stroke-linecap="round" stroke-linejoin="round" />
    <path d="M30 140 h40 M54 128 v12 M62 128 v12" stroke={ink} stroke-width="3" stroke-linecap="round" />
    <path d="M70 140 q40 0 40 -24" fill="none" stroke={ink} stroke-width="3" />
  {/if}
</svg>

<style>
  .pic { display: block; width: 100%; max-width: 420px; height: auto; margin: 0.4em 0 0.8em; }
</style>
