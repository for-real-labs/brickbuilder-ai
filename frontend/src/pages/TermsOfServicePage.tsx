import { CREATOR_BRICK_DISCOUNT_PERCENT } from '../utils/planDisplay';
import { CompatibleBricks } from '../components/CompatibleBricks';
import React from "react";
import { ArrowLeft, FileText } from "lucide-react";
import { Link } from "react-router-dom";
import posthog from "posthog-js";
import { SEO } from "../components/SEO";
import { SiteFooter } from "../components/SiteFooter";

const sections: [string, React.ReactNode][] = [
  ["Service and eligibility", "BrickBuilder AI is operated by BrickBuilder, Inc. It provides tools to create, edit, preview, store, and export brick models. You must be at least 13 years old, or the higher minimum age required where you live. If you are below the age of legal majority, use the service with your parent or guardian’s permission. Connected applications may have their own age requirements."],
  ["Generation access and credits", "An active subscription is required to generate or edit models with AI. AI edits to models created at the 2-credit rate still reserve 2 credits. All parts builds/edits and AI image/text-to-mesh conversions reserve 20 credits. Optional Pip previews cost 5 credits for up to three regular ideas or 10 credits for up to nine ideas using your parts. The full price applies if at least one preview is ready. If none succeed, there is no charge. A full build costs extra. Failed or canceled builds return credits to their original period. After 15 failed or canceled AI attempts within 24 hours, new BrickBuilder-funded builds and edits pause until fewer than 15 remain in that window; running builds reserve retry slots too. You can try Verify once per unverified Pip draft, including during a build cooldown. This applies to every plan. Upgrades do not remove the pause. Personal API-key work is exempt. Importing LDraw/GLB/OBJ, manual edits, resizing, instructions, and downloads do not use credits. Web subscription monthly credits reset without rollover. One-time credit packs and credits purchased through Apple subscriptions roll over and never expire, including after cancellation. An active paid monthly plan is required to buy additional credits. One-time purchases do not renew or include subscription features. Web purchase credits use the monthly plan rate and round up to whole credits. In the iOS app, credit packs are consumable Apple purchases at the localized price shown before confirmation. Refunded or revoked purchases may have their granted credits removed. Balances preserved when subscriptions launched are legacy bonus credits that do not expire. Up to 5 legacy bonus credits per calendar month can be used for eligible 2-credit edits after monthly credits; bonuses cannot fund All parts or AI mesh conversions. Credits are service allowances with no cash value. One build may run at a time. Capacity limits and any account restrictions still apply to every plan. No purchase is required to contribute to the open-source project."],
  ["Apple subscriptions", "In the iOS app, subscriptions are purchased through Apple at the localized price shown before confirmation. Payment is charged to your Apple account. Subscriptions automatically renew unless canceled at least 24 hours before the current period ends. Manage or cancel in My billing → Manage Apple subscription, or Apple account subscription settings. Paid features remain available through the paid period. Each paid monthly renewal adds the listed credits; unused Apple credits never expire. Restore purchases while signed into the BrickBuilder account used for the original purchase. Apple handles subscription billing and refund requests. Physical brick kits use a separate checkout."],
  ["Web monthly subscriptions and cancellation", <>Paid plans are billed in US dollars through Stripe and renew automatically each month until canceled. Your price and monthly credit allowance are shown before checkout. Open My billing → Cancel subscription to cancel through Stripe before your next renewal. Your paid plan and remaining monthly credits continue until the end of your paid billing period, then AI generation access ends. Saved LEGO® sets and bonus credits remain available. Upgrades add the difference in monthly credits after payment; Stripe shows the prorated charge before you confirm. Downgrades take effect at renewal. For billing errors or refund requests, contact support@brickbuilder.ai. Physical brick kits are separate purchases. Only active Creator subscriptions through Stripe or Apple include {CREATOR_BRICK_DISCOUNT_PERCENT}% off the regular price of <CompatibleBricks source="terms" />. Savings are applied automatically when signed in. Shipping is estimated separately and excluded from this discount. Eligible promo codes apply to the discounted price of <CompatibleBricks source="terms" />. One-time credit packs do not include this benefit. The final price and conditions appear at checkout.</>],
  ["Accounts and connected applications", "Keep your account credentials private. You are responsible for activity you authorize through your account. Connecting an application such as ChatGPT or Claude lets that application use the BrickBuilder tools you approve, including account information, model status and files, generation, and editing. You can revoke the connection through your account’s authorization controls. The connected application’s own terms and privacy practices also apply."],
  ["Your content and generated models", "You retain the rights you already hold in content you submit. You give BrickBuilder and its service providers permission to process and store that content as needed to provide the features you request. Sharing a model to the community makes it publicly available through the community features. You may view, export, and use generated models, subject to any third-party rights. AI output may resemble other output or contain errors; no exclusive rights or clearance of third-party rights is guaranteed."],
  ["Acceptable use", "Use the service lawfully and submit only content you are entitled to use. Do not attempt to access another account’s private models, bypass authentication or usage limits, disrupt the service, or abuse connected tools. Access may be limited to protect users, accounts, and service availability."],
  ["Model limitations", "Automated geometry checks and previews do not guarantee physical buildability, part availability, structural stability, or suitability for a particular use. Inspect downloaded models, parts lists, and instructions before ordering parts or assembling a design. BrickBuilder AI is independent and is not affiliated with or sponsored by the LEGO Group."],
] as const;

export default function TermsOfServicePage() {
  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <SEO title="Terms of Service — BrickBuilder" description="Terms for BrickBuilder AI model tools, credits, and monthly subscriptions." url="https://brickbuilder.ai/terms" />
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto max-w-5xl px-4 py-4 sm:px-6">
          <Link to="/" onClick={() => posthog.capture("terms_of_service_interaction", { action: "return_home" })} className="inline-flex items-center gap-2 text-sm font-semibold text-slate-600 hover:text-[#f44336]">
            <ArrowLeft className="h-4 w-4" aria-hidden="true" />Back to BrickBuilder
          </Link>
        </div>
      </header>
      <main className="mx-auto max-w-5xl px-4 py-12 sm:px-6 sm:py-16">
        <div className="mb-10 max-w-3xl">
          <FileText className="mb-5 h-8 w-8 text-[#f44336]" aria-hidden="true" />
          <h1 className="text-4xl font-black tracking-tight sm:text-5xl">Terms of Service</h1>
          <p className="mt-5 text-lg leading-8 text-slate-600">These terms apply when you use BrickBuilder AI’s model tools.</p>
          <p className="mt-4 text-sm text-slate-500">Effective November 21, 2026 · Operator: BrickBuilder, Inc.</p>
        </div>
        <div className="max-w-3xl space-y-8 rounded-2xl border border-slate-200 bg-white p-5 sm:p-8">
          {sections.map(([title, text]) => <section key={title} className="space-y-3 border-b border-slate-200 pb-8">
            <h2 className="text-xl font-bold sm:text-2xl">{title}</h2>
            <p className="text-[15px] leading-7 text-slate-600 sm:text-base">{text}</p>
          </section>)}
          <section className="space-y-3">
            <h2 className="text-xl font-bold sm:text-2xl">Privacy, support, and ending use</h2>
            <p className="text-[15px] leading-7 text-slate-600 sm:text-base">Our <Link to="/privacy" onClick={() => posthog.capture("terms_of_service_interaction", { action: "view_privacy" })} className="font-semibold text-[#c62828] underline">Privacy Policy</Link> explains information handling. You may stop using the service and disconnect applications at any time. Delete your account in Profile → Settings → Delete account. For support, email <a href="mailto:support@brickbuilder.ai" onClick={() => posthog.capture("terms_of_service_interaction", { action: "email_support" })} className="font-semibold text-[#c62828] underline break-all">support@brickbuilder.ai</a>.</p>
          </section>
        </div>
      </main>
      <SiteFooter />
    </div>
  );
}
