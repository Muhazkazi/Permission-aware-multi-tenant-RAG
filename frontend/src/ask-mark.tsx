/** Decorative speech bubbles for the Ask heading. */
export function AskMark() {
  return (
    <svg aria-hidden viewBox="0 0 180 96" className="ask-mark" fill="none">
      <defs>
        <linearGradient id="ask-violet" x2=".78" y2="1">
          <stop stopColor="var(--violet-300)" />
          <stop offset=".46" stopColor="var(--violet-500)" />
          <stop offset="1" stopColor="var(--violet-700)" />
        </linearGradient>
        <linearGradient id="ask-rim" x2=".36" y2="1">
          <stop stopColor="white" stopOpacity=".85" />
          <stop offset="1" stopColor="var(--violet-400)" stopOpacity=".5" />
        </linearGradient>
        <radialGradient id="ask-halo">
          <stop stopColor="var(--violet-500)" stopOpacity=".32" />
          <stop offset="1" stopColor="var(--violet-500)" stopOpacity="0" />
        </radialGradient>
      </defs>
      <ellipse cx="90" cy="54" rx="88" ry="42" fill="url(#ask-halo)" />
      <g transform="rotate(10 114 42)">
        <path
          d="M91 15h31q14 0 14 14v17q0 11-10 14v9l-14-9H91Q77 60 77 46V29Q77 15 91 15Z"
          fill="var(--violet-400)"
          fillOpacity=".45"
          stroke="var(--violet-400)"
        />
      </g>
      <g transform="rotate(-7 80 54)">
        <path
          d="M58 27h45q15 0 15 15v22q0 15-15 15H74L60 89V79Q43 79 43 64V42Q43 27 58 27Z"
          fill="var(--violet-700)"
        />
        <path
          d="M58 24h45q15 0 15 15v22q0 15-15 15H74L60 86V76Q43 76 43 61V39Q43 24 58 24Z"
          fill="url(#ask-violet)"
          stroke="url(#ask-rim)"
          strokeWidth="1.5"
        />
        <path
          d="M63 44h35M63 56h21"
          stroke="white"
          strokeLinecap="round"
          strokeWidth="4"
        />
      </g>
      <path
        d="M41 7q1 9 10 10-9 1-10 10-1-9-10-10 9-1 10-10ZM149 53q1 7 8 8-7 1-8 8-1-7-8-8 7-1 8-8Z"
        fill="var(--accent)"
      />
      <circle cx="23" cy="51" r="2.5" fill="var(--violet-400)" />
      <circle cx="154" cy="29" r="2" fill="var(--violet-400)" />
    </svg>
  );
}
