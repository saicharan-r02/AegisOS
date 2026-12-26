export function Logo() {
  return (
    <span className="logo">
      <svg width="30" height="30" viewBox="0 0 32 32" aria-hidden="true">
        <path d="M2 16h28" stroke="var(--bad)" strokeWidth="1.5" opacity="0.7" />
        <path d="M5 11l5 10M13 11l5 10M21 11l5 10" stroke="var(--accent)" strokeWidth="3" strokeLinecap="round" />
      </svg>
      <span>
        PR Pilot <small>AegisOS</small>
      </span>
    </span>
  )
}
