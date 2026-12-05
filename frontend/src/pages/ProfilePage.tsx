import { PageHeader } from "@/components/layout/PageHeader";
import type { Item } from "@/components/profile/ItemSection";
import { ItemSection } from "@/components/profile/ItemSection";
import { PersonalDetailsForm } from "@/components/profile/PersonalDetailsForm";
import { SECTIONS } from "@/components/profile/sections";
import { Button } from "@/components/ui/button";
import { Alert } from "@/components/ui/form";
import { errorMessage } from "@/lib/api";
import { useProfile } from "@/lib/profile";

export function ProfilePage() {
  const profile = useProfile();

  return (
    <>
      <PageHeader
        title="My Profile"
        description="The only source of facts for your emails and application answers. The AI never adds anything that is not here."
      />
      {profile.isPending && <p className="text-sm text-muted-foreground">Loading your profile…</p>}
      {profile.isError && (
        <div className="space-y-3">
          <Alert>{errorMessage(profile.error)}</Alert>
          <Button variant="outline" onClick={() => profile.refetch()}>
            Try again
          </Button>
        </div>
      )}
      {profile.data && (
        <div className="flex flex-col gap-6">
          <PersonalDetailsForm key={profile.data.id} profile={profile.data} />
          {SECTIONS.map((section) => (
            <ItemSection
              key={section.key}
              section={section}
              items={profile.data[section.key] as unknown as Item[]}
            />
          ))}
        </div>
      )}
    </>
  );
}
