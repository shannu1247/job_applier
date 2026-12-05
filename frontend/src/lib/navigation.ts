import {
  BarChart3,
  Bot,
  FileSpreadsheet,
  FileText,
  History,
  LayoutDashboard,
  ListChecks,
  Mail,
  Reply,
  Search,
  Settings,
  User,
  type LucideIcon,
} from "lucide-react";

export type NavItem = {
  path: string;
  label: string;
  icon: LucideIcon;
  description: string;
  /** Roadmap phase that builds the real page (see docs/PLAN.md). */
  phase: number;
};

/** One list drives both the sidebar and the routes, so they never drift apart. */
export const NAV_ITEMS: NavItem[] = [
  { path: "/", label: "Dashboard", icon: LayoutDashboard, description: "Overview of your job hunt.", phase: 12 },
  { path: "/profile", label: "My Profile", icon: User, description: "Your details: the only source of facts for emails and answers.", phase: 3 },
  { path: "/resumes", label: "Resume Management", icon: FileText, description: "Upload, parse and choose resumes.", phase: 4 },
  { path: "/analyzer", label: "Job Analyzer", icon: Search, description: "Paste a job post to extract its requirements and match score.", phase: 5 },
  { path: "/cold-email", label: "Cold Email Generator", icon: Mail, description: "Write a short, personal email and send it after you approve.", phase: 7 },
  { path: "/apply", label: "Job Application Automation", icon: Bot, description: "Fill application forms for review before you submit.", phase: 9 },
  { path: "/applications", label: "Application Tracker", icon: ListChecks, description: "Every application and its status.", phase: 2 },
  { path: "/excel", label: "Excel Job Tracker", icon: FileSpreadsheet, description: "Edit outcomes and download Job_Application_Tracker.xlsx.", phase: 10 },
  { path: "/follow-ups", label: "Follow-up Emails", icon: Reply, description: "Polite follow-ups, sent only after approval.", phase: 11 },
  { path: "/emails", label: "Email History", icon: History, description: "Everything sent from your Gmail by this app.", phase: 8 },
  { path: "/analytics", label: "Analytics", icon: BarChart3, description: "Response and conversion rates over time.", phase: 12 },
  { path: "/settings", label: "Settings", icon: Settings, description: "Gmail connection, AI model and defaults.", phase: 8 },
];
