// Shows an API/network error: the message plus, for validation errors, one line per problem field.
const HINTS = {
  UNAUTHORIZED: "Sign in again to continue.",
  INVALID_TOKEN: "Sign in again to continue.",
  UNSUPPORTED_MEDIA_TYPE: "Use a JPEG or PNG photo.",
  PAYLOAD_TOO_LARGE: "Use a photo smaller than 5 MB.",
  AI_UNAVAILABLE: "The photo was not analyzed. Try again in a moment.",
  AI_INVALID_RESPONSE: "Try again, or use a clearer photo.",
  NUTRITION_NOT_FOUND: "No suitable USDA record or valid AI estimate was available. Provide known ingredients in the optional details, or try another photo.",
  RATE_LIMITED: "Wait for the rate limit to reset before trying again.",
  NUTRITION_UNAVAILABLE: "No partial totals are shown. Try again later.",
  ANALYSIS_TIMEOUT: "Try again, or use a smaller photo.",
  SERVICE_UNAVAILABLE: "The history database is temporarily unavailable.",
};

export default function ErrorBanner({ error, onClose }) {
  return (
    <div className="banner error" role="alert">
      <div>
        <strong>{error.message}</strong>
        {HINTS[error.code] && <p>{HINTS[error.code]}</p>}
        {error.details?.length > 0 && (
          <ul>
            {error.details.map((d, i) => (
              <li key={i}>
                <code>{d.field}</code> {d.message}
              </li>
            ))}
          </ul>
        )}
      </div>
      {onClose && (
        <button className="link" onClick={onClose} aria-label="Dismiss error">
          &times;
        </button>
      )}
    </div>
  );
}
