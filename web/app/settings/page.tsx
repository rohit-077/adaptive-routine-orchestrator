"use client";

import { User, Target, Lock, Calendar, BarChart3, Bell, Shield } from "lucide-react";
import { ErrorBanner } from "../../components/ui/Empty";
import { useFetch } from "../../lib/hooks";
import { getMe } from "../../lib/endpoints";
import { AroApiError } from "../../lib/api";
import { ProfileSection } from "../../components/settings/ProfileSection";
import { GoalsSection } from "../../components/settings/GoalsSection";
import { ConstraintsSection } from "../../components/settings/ConstraintsSection";
import { CalendarSection } from "../../components/settings/CalendarSection";
import { MetricsSection } from "../../components/settings/MetricsSection";
import { RulesSection } from "../../components/settings/RulesSection";
import { NotificationsSection } from "../../components/settings/NotificationsSection";

export default function SettingsPage() {
  const { data: me, error, loading, refresh } = useFetch(getMe, []);

  if (loading) return <p className="text-sm text-cocoa-500">Loading settings…</p>;
  if (error) {
    return (
      <ErrorBanner
        title="Couldn't load profile"
        detail={error instanceof AroApiError ? error.body.detail ?? error.body.title : String(error)}
      />
    );
  }
  if (!me) return null;

  return (
    <div className="space-y-5">
      <div className="space-y-1">
        <p className="text-xs uppercase tracking-wider text-brand-700 font-semibold">Settings</p>
        <h1 className="text-2xl font-semibold tracking-tight text-cocoa-900">Your account</h1>
      </div>
      <SectionHeader icon={<User size={14} aria-hidden />} title="Profile" />
      <ProfileSection me={me} onChanged={refresh} />
      <SectionHeader icon={<Target size={14} aria-hidden />} title="Goals" />
      <GoalsSection userDomains={me.domains} />
      <SectionHeader icon={<Lock size={14} aria-hidden />} title="Constraints" />
      <ConstraintsSection />
      <SectionHeader icon={<Calendar size={14} aria-hidden />} title="Calendar" />
      <CalendarSection />
      <SectionHeader icon={<BarChart3 size={14} aria-hidden />} title="Metrics" />
      <MetricsSection />
      <SectionHeader icon={<Bell size={14} aria-hidden />} title="Notifications" />
      <NotificationsSection />
      <SectionHeader icon={<Shield size={14} aria-hidden />} title="Rules" />
      <RulesSection userDomains={me.domains} />
    </div>
  );
}

function SectionHeader({ icon, title }: { icon: React.ReactNode; title: string }) {
  return (
    <h2 className="-mb-2 flex items-center gap-1.5 px-1 pt-2 text-xs font-semibold uppercase tracking-wider text-brand-700">
      <span aria-hidden>{icon}</span>
      {title}
    </h2>
  );
}
