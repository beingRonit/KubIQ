import { Link } from "react-router-dom";

export default function Footer() {
  const year = new Date().getFullYear();
  return (
    <footer className="border-t border-line">
      <div className="md:pl-[264px]">
        <div className="mx-auto flex w-full max-w-[1440px] flex-col items-start justify-between gap-3 px-4 py-6 sm:flex-row sm:items-center sm:px-7 lg:px-10">
          <p className="text-xs text-muted">
            © {year} KubIQ. See Beyond Your Spending.
          </p>
          <nav aria-label="Legal" className="flex flex-wrap gap-x-5 gap-y-2 text-xs font-medium">
            <Link to="/privacy-policy" className="text-muted transition-colors hover:text-ink hover:underline">
              Privacy Policy
            </Link>
            <Link to="/terms" className="text-muted transition-colors hover:text-ink hover:underline">
              Terms and Conditions
            </Link>
          </nav>
        </div>
      </div>
    </footer>
  );
}
