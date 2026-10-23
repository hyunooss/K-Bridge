/* Decorative only. The traveller page owns positioning and its stacking context. */
(function (root) {
  'use strict';

  const preface = '訓民正音國之語音異乎中國與文字不相流通故愚民有所欲言而終不得伸其情者多矣予爲此憫然新制二十八字欲使人人易習便於日用耳';

  root.KBridgeBackgroundHunmin = {
    name: 'KBridgeBackgroundHunmin',
    template: `<div class="background-hunmin" aria-hidden="true">
      <div class="background-hunmin__page" lang="zh-Hant">${preface.repeat(8)}</div>

      <svg class="background-hunmin__ornament background-hunmin__cloud" viewBox="0 0 420 200" fill="none" focusable="false" aria-hidden="true">
        <path d="M17 126h112c-23 0-39-13-39-30 0-18 16-32 36-32 9 0 18 3 24 9 2-24 22-42 47-42 24 0 43 16 47 37 7-5 16-8 25-8 24 0 44 17 44 38 0 20-18 36-41 36h131" />
        <path d="M0 146h166c20 0 33-10 33-22 0-11-10-20-23-20-10 0-18 6-18 14 0 6 5 11 11 11" />
        <path d="M66 163h203c18 0 33-11 33-25 0-12-11-22-25-22-12 0-21 7-21 16 0 7 6 12 13 12" />
        <path d="M111 89c0-10 9-18 20-18m37-3c5-15 19-25 35-25m56 31c12-5 25-1 31 9M31 178h203m41 0h81" />
      </svg>

      <svg class="background-hunmin__ornament background-hunmin__lotus" viewBox="0 0 240 240" fill="none" focusable="false" aria-hidden="true">
        <g>
          <path d="M120 110C86 85 91 50 120 18c29 32 34 67 0 92Z" />
          <path d="M120 110C86 85 91 50 120 18c29 32 34 67 0 92Z" transform="rotate(45 120 120)" />
          <path d="M120 110C86 85 91 50 120 18c29 32 34 67 0 92Z" transform="rotate(90 120 120)" />
          <path d="M120 110C86 85 91 50 120 18c29 32 34 67 0 92Z" transform="rotate(135 120 120)" />
          <path d="M120 110C86 85 91 50 120 18c29 32 34 67 0 92Z" transform="rotate(180 120 120)" />
          <path d="M120 110C86 85 91 50 120 18c29 32 34 67 0 92Z" transform="rotate(225 120 120)" />
          <path d="M120 110C86 85 91 50 120 18c29 32 34 67 0 92Z" transform="rotate(270 120 120)" />
          <path d="M120 110C86 85 91 50 120 18c29 32 34 67 0 92Z" transform="rotate(315 120 120)" />
        </g>
        <circle cx="120" cy="120" r="13" />
        <circle cx="120" cy="120" r="5" />
      </svg>

      <svg class="background-hunmin__ornament background-hunmin__knot" viewBox="0 0 220 390" fill="none" focusable="false" aria-hidden="true">
        <path d="M110 16v28m0-14c-24-24-44-7-32 9l32 35 32-35c12-16-8-33-32-9Z" />
        <path d="M110 57 160 107 110 157 60 107 110 57Zm0 17 33 33-33 33-33-33 33-33Z" />
        <path d="M88 85C63 53 36 66 48 91c10 18 32 17 62 16m22-22c25-32 52-19 40 6-10 18-32 17-62 16M88 129c-25 32-52 19-40-6 10-18 32-17 62-16m22 22c25 32 52 19 40-6-10-18-32-17-62-16" />
        <path d="M110 157v31m-11 0h22v17H99zM99 205 74 346q36 21 72 0l-25-141M103 205 90 352m17-147-4 152m10-152 4 152m0-152 13 147M96 217h28" />
      </svg>
    </div>`
  };
})(typeof window === 'undefined' ? globalThis : window);
