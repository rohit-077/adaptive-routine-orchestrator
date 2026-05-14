import Link from "next/link";
import { Card, CardTitle } from "../components/ui/Card";
import { Button } from "../components/ui/Button";

export default function NotFound() {
  return (
    <Card>
      <CardTitle>Not found</CardTitle>
      <p className="mt-2 text-sm text-cocoa-700">That page doesn&apos;t exist.</p>
      <div className="mt-3">
        <Link href="/today"><Button>Back to Today</Button></Link>
      </div>
    </Card>
  );
}
