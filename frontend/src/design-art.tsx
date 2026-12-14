// Isometric sheets with the Folio mark. Entirely decorative and local to the gallery.
export function Sheets() {
  return (
    <svg
      aria-hidden
      viewBox="0 0 460 200"
      fill="none"
      className="pointer-events-none absolute right-[-36px] top-0 h-full w-48 sm:right-0 sm:w-[42%]"
    >
      <defs>
        <linearGradient id="foil" x2="0.85" y2="1">
          <stop stopColor="#ded6ff" />
          <stop offset=".32" stopColor="#a999ff" />
          <stop offset=".74" stopColor="#7754f6" />
          <stop offset="1" stopColor="#4124ac" />
        </linearGradient>
        <linearGradient id="rim">
          <stop stopColor="#9e91fb" />
          <stop offset=".51" stopColor="#6843ff" />
          <stop offset=".54" stopColor="#bcadff" />
          <stop offset="1" stopColor="#4123a1" />
        </linearGradient>
        <radialGradient id="halo">
          <stop stopColor="#8567ff" stopOpacity=".36" />
          <stop offset="1" stopColor="#8567ff" stopOpacity="0" />
        </radialGradient>
        <pattern
          id="lattice"
          width="100"
          height="54"
          patternUnits="userSpaceOnUse"
          className="text-primary"
        >
          <path
            d="M0 0L100 54M0 54L100 0"
            stroke="currentColor"
            strokeOpacity=".25"
          />
          <circle cx="50" cy="27" r="2" fill="currentColor" />
        </pattern>
        <radialGradient id="grid-fade">
          <stop stopColor="white" />
          <stop offset="1" stopColor="white" stopOpacity="0" />
        </radialGradient>
        <mask id="fade">
          <ellipse cx="240" cy="100" rx="230" ry="100" fill="url(#grid-fade)" />
        </mask>
        <path
          id="sheet"
          d="M-93 -7L-14 -49Q0 -56 14 -49L93 -7Q106 0 93 7L14 49Q0 56 -14 49L-93 7Q-106 0 -93 -7Z"
        />
        <g id="layer">
          <use href="#sheet" y="6" fill="url(#rim)" stroke="url(#rim)" />
          <use href="#sheet" fill="url(#foil)" stroke="#d3caff" />
        </g>
      </defs>
      <ellipse cx="248" cy="101" rx="200" ry="99" fill="url(#halo)" />
      <rect
        width="460"
        height="200"
        fill="url(#lattice)"
        className="text-primary"
        mask="url(#fade)"
      />
      <g transform="translate(250 74)">
        <use href="#layer" y="46" opacity=".42" />
        <use href="#layer" y="23" opacity=".74" />
        <use href="#layer" />
        <path
          transform="matrix(1.65 .89 -1.65 .89 0 -27)"
          fill="white"
          d="M2 7a4 4 0 0 1 4-4h19l-5 6H9v18H6a4 4 0 0 1-4-4z M12 12h18l-5 6H12zm0 9h10l-5 6h-5z"
        />
      </g>
      <g stroke="currentColor" strokeWidth="1.5" className="text-primary">
        <path d="M112 90h12m-6 -6v12M372 109h12m-6 -6v12M340 32h8m-4 -4v8" />
      </g>
    </svg>
  );
}
