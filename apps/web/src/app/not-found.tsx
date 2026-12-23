import Link from "next/link";
import { PageHeader, primaryLink } from "@/components/layout/page-header";

export default function NotFound() {
  return (
    <div className="mx-auto w-full max-w-3xl space-y-6">
      <PageHeader title="Page not found" description="There is nothing at this address. It may have moved, or the link is wrong." />
      <Link href="/" className={primaryLink}>Go to the overview</Link>
    </div>
  );
}
