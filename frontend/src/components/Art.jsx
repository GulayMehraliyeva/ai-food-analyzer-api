// A cut-paper still life. The same segment geometry repeats in the fruit and the upload vignette.
function Slice({ x, y, r, angle = 0, pink = false }) {
  return (
    <g transform={"translate(" + x + " " + y + ") rotate(" + angle + ") scale(" + r / 100 + ")"}>
      <circle r="100" fill={pink ? "#ee5d37" : "#ff8b21"} />
      <circle r="94" fill="#ffefbf" />
      {Array.from({ length: 10 }, (_, i) => (
        <g key={i} transform={"rotate(" + i * 36 + ")"}>
          <path
            d="M-1 -14L-23 -78Q-26 -86 -18 -87Q-4 -91 19 -87Q25 -86 23 -79L4 -14Q1 -7 -1 -14"
            fill={(pink ? ["#ff6542", "#fc8051", "#f65a31"] : ["#ffad24", "#ff8c12", "#ffa115"])[i % 3]}
          />
          <path
            d="M-13 -79L-4 -55M-5 -81L-2 -66M13 -71L6 -45M3 -51L1 -36"
            stroke="#fff4bb"
            strokeLinecap="round"
            strokeWidth="2.2"
            opacity=".5"
          />
          {i % 3 === 1 && <path d="M-1 -48Q-9 -35 0 -31Q6 -34 -1 -48" fill="#fff4c9" />}
        </g>
      ))}
    </g>
  );
}
function Leaf({ x, y, angle = 0, s = 1, color = "#164e3c", flip = 1 }) {
  return (
    <g transform={"translate(" + x + " " + y + ") rotate(" + angle + ") scale(" + s + " " + s * flip + ")"}>
      <path d="M0 0C38 -63 129 -71 204 -12C145 -8 113 86 0 0" fill={color} />
      <path
        d="M5 -1Q98 -26 170 -16M59 -13L95 -39M94 -17L140 1M35 -8L65 16"
        fill="none"
        stroke="#d6e78d"
        opacity=".55"
        strokeWidth="2.4"
        strokeLinecap="round"
      />
    </g>
  );
}
export function Fruit() {
  return (
    <svg className="fruit" aria-hidden="true" viewBox="0 0 300 195">
      <ellipse cx="145" cy="171" rx="116" ry="9" fill="#243f25" opacity=".11" />
      <Leaf x={136} y={109} s={0.56} angle={-50} color="#598846" />
      <Leaf x={124} y={89} s={0.46} angle={-95} />
      <circle cx="109" cy="110" r="63" fill="#ff9127" />
      <path d="M53 136Q60 162 94 171Q139 181 164 139Q128 157 107 144" fill="#f47223" />
      <Leaf x={107} y={54} angle={174} s={0.42} color="#28664c" />
      <Slice x={185} y={119} r={59} angle={-10} pink />
      <Leaf x={212} y={158} s={0.34} angle={-15} />
      <path
        d="M67 95q3 -12 19 -21M229 35v24M217 47h24M42 103v12M36 109h12"
        fill="none"
        stroke="#fff6ce"
        strokeWidth="5"
        strokeLinecap="round"
      />
    </svg>
  );
}
export function StillLife() {
  return (
    <div className="still" aria-hidden="true">
      <svg viewBox="0 0 700 850" preserveAspectRatio="xMidYMid slice">

        <circle cx="350" cy="446" r="269" fill="#fff7d5" opacity=".64" />
        <path d="M-30 726Q190 646 834 639L732 897H-30" fill="#a4bf73" />
        <ellipse cx="344" cy="702" rx="294" ry="24" fill="#779e52" />
        <path
          d="M330 399Q421 183 767 82M480 228Q566 183 570 16"
          fill="none"
          stroke="#245039"
          strokeWidth="9"
        />
        <Leaf x={461} y={244} s={1.42} angle={19} color="#2d6540" />
        <Leaf x={412} y={273} s={1.41} angle={-119} />
        <Leaf x={555} y={116} s={1.24} angle={-166} color="#59853c" />
        <Leaf x={570} y={73} s={1.36} angle={-47} color="#296341" />
        <Leaf x={620} y={145} s={1.05} angle={21} />
        <Leaf x={389} y={308} s={1.56} angle={189} color="#417d3b" flip={-1} />
        <path fill="#ff8a1a" d="M357 334C532 294 611 477 519 600C438 716 224 675 184 522Q141 344 357 334" />
        <path fill="#fd6b18" d="M196 550C328 672 505 583 546 457C589 740 249 729 196 550" />
        <path d="M312 336q29 13 45 -14q-1 21 33 21q-50 20 -78 -7" fill="#466731" />
        <path
          d="M249 402Q267 374 301 370M234 429L232 434"
          fill="none"
          stroke="#ffe184"
          strokeWidth="12"
          strokeLinecap="round"
        />
        <Leaf x={133} y={623} s={1.38} angle={-124} color="#286044" />
        <Leaf x={83} y={666} s={1.24} angle={-158} color="#76a742" />
        <Slice x={217} y={564} r={151} angle={14} pink />
        <Leaf x={513} y={671} angle={-50} s={1.48} />
        <Leaf x={558} y={672} angle={-15} s={1.26} color="#648e3c" />
        <g transform="rotate(-14 476 635)">
          <path d="M318 597A161 161 0 0 0 640 597" fill="#f67b12" />
          <path d="M325 594A154 154 0 0 0 633 594" fill="#fff4c8" />
          {Array.from({ length: 6 }, (_, i) => (
            <path
              transform={"translate(479 594) rotate(" + (15 + i * 30) + ")"}
              key={i}
              d="M14 -1L136 -33Q143 -34 144 -21Q147 0 144 23Q143 34 137 33L14 1"
              fill={i % 2 ? "#ffbe21" : "#ffa20c"}
            />
          ))}
        </g>
        <path
          d="M92 127q5 31 26 33q-21 4 -26 34q-4 -30 -26 -34q23 -3 26 -33M613 354q3 25 22 28q-19 5 -22 28q-5 -24 -23 -28q21 -6 23 -28"
          fill="#fffce2"
        />

      </svg>
    </div>
  );
}
