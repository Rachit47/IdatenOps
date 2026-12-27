import { describe, expect, it } from "vitest";
import {
  BOOKING_STATUS_LABELS,
  COMM_CHANNEL_LABELS,
  DELIVERY_STATUS_LABELS,
  formatLabel,
  IDENTITY_TYPE_LABELS,
  INSPECTION_STATUS_LABELS,
  LEAD_STAGE_LABELS,
  POLICY_AUDIENCE_LABELS,
  POLICY_STATUS_LABELS,
  PROPOSAL_STATUS_LABELS,
  STREAM_EVENT_LABELS,
} from "@/lib/formatters/labels";
import { formatInr, formatInrCompact, formatKilometres } from "@/lib/formatters/currency";
import { formatOverdueAge } from "@/lib/formatters/datetime";

describe("labels formatter", () => {
  it("covers the live backend LeadStage enum values including won/lost/invalid", () => {
    for (const stage of [
      "new",
      "attempted_contact",
      "contacted",
      "qualified",
      "test_drive_requested",
      "negotiation",
      "won",
      "lost",
      "invalid",
    ]) {
      expect(LEAD_STAGE_LABELS[stage]).toBeTruthy();
      expect(LEAD_STAGE_LABELS[stage]).not.toContain("_");
    }
  });

  it("never emits snake_case strings in any label dictionary", () => {
    const dictionaries = [
      LEAD_STAGE_LABELS,
      INSPECTION_STATUS_LABELS,
      BOOKING_STATUS_LABELS,
      PROPOSAL_STATUS_LABELS,
      COMM_CHANNEL_LABELS,
      DELIVERY_STATUS_LABELS,
      POLICY_STATUS_LABELS,
      POLICY_AUDIENCE_LABELS,
      IDENTITY_TYPE_LABELS,
      STREAM_EVENT_LABELS,
    ];
    for (const dictionary of dictionaries) {
      for (const value of Object.values(dictionary)) {
        expect(value).not.toContain("_");
      }
    }
  });

  it("formats unknown enum tokens into plain English instead of raw snake_case", () => {
    expect(formatLabel(LEAD_STAGE_LABELS, "custom_pending_review")).toBe("Custom pending review");
    expect(formatLabel(LEAD_STAGE_LABELS, null)).toBe("Unknown");
  });
});

describe("currency and datetime formatters", () => {
  it("formats Indian rupees and kilometres cleanly", () => {
    expect(formatInr(1250000)).toContain("12,50,000");
    expect(formatInrCompact(1250000)).toBe("₹12.50 L");
    expect(formatInrCompact(15000000)).toBe("₹1.50 Cr");
    expect(formatKilometres(24500)).toBe("24,500 km");
  });

  it("classifies overdue severity thresholds accurately", () => {
    const now = Date.parse("2026-12-28T00:00:00Z");
    expect(formatOverdueAge("2026-12-29T00:00:00Z", now).severity).toBe("ok");
    expect(formatOverdueAge("2026-12-27T00:00:00Z", now).severity).toBe("d1");
    expect(formatOverdueAge("2026-12-23T00:00:00Z", now).severity).toBe("d2");
    expect(formatOverdueAge("2026-12-10T00:00:00Z", now).severity).toBe("d3");
  });
});
