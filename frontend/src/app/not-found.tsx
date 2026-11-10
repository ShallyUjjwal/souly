import Link from "next/link";
import { buttonVariants } from "@/components/ui/button";

export default function NotFound() {
  return (
    <div className="mx-auto flex h-full w-full max-w-3xl flex-col items-center justify-center px-6 py-24 text-center">
      <p className="text-sm font-medium text-subtle-foreground">404</p>
      <h1 className="mt-2 text-lg font-semibold">This page does not exist</h1>
      <p className="mt-1 max-w-sm text-sm text-muted-foreground">
        The page you are looking for may have been moved or removed.
      </p>
      <Link href="/" className={buttonVariants({ className: "mt-5" })}>
        Back to workspace
      </Link>
    </div>
  );
}
