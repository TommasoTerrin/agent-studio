import Link from "next/link";
import { redirect } from "next/navigation";
import { buttonVariants } from "@/components/ui/button";
import { getSession } from "@/lib/session";

export default async function Home() {
  if (await getSession()) redirect("/studio");
  return (
    <section className="max-w-3xl">
      <h1 className="text-5xl leading-[1.05] sm:text-7xl">
        Know how your experience meets the role.
      </h1>
      <p className="mt-8 max-w-[60ch] font-heading text-xl leading-relaxed text-muted-foreground">
        Job Screening compares the postings you paste with a structured candidate profile, and
        writes a printable report where every claim traces back to that profile and each posting is
        ranked by how well it fits.
      </p>
      <div className="mt-10 flex flex-wrap items-center gap-4 border-t border-border pt-6">
        <Link href="/sign-up" className={buttonVariants({ size: "lg" }) + " px-4 no-underline"}>
          Create account
        </Link>
        <p className="text-sm text-muted-foreground">New accounts start with 10 credits.</p>
      </div>
    </section>
  );
}
