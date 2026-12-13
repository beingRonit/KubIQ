/**
 * Odometer-style number: each digit lives in a fixed column whose strip
 * translates to the current digit, so a real value change rolls the digits.
 * First render mounts already at the real value (no count-from-zero); the CSS
 * transition only fires when a digit actually changes. Reduced motion is
 * handled by the global prefers-reduced-motion override in index.css.
 */
const DIGITS = ["0", "1", "2", "3", "4", "5", "6", "7", "8", "9"];

export default function AnimatedNumber({ value, format, className }) {
  if (value == null || Number.isNaN(value)) {
    return <span className={className}>—</span>;
  }
  const text = String(format(value));
  return (
    <span className={className}>
      <span className="odo" aria-hidden="true">
        {Array.from(text).map((char, index) =>
          char >= "0" && char <= "9" ? (
            <span className="odo-col" key={`d${index}`}>
              <span className="odo-strip" style={{ transform: `translateY(-${char}em)` }}>
                {DIGITS.map((digit) => (
                  <span key={digit}>{digit}</span>
                ))}
              </span>
            </span>
          ) : (
            <span className="odo-sep" key={`s${index}`}>{char}</span>
          )
        )}
      </span>
      <span className="sr-only">{text}</span>
    </span>
  );
}
