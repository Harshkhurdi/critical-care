import { expect, test } from "@playwright/test";
import { stageLabels } from "../app/verification-jobs";

test("verification and recovery stages preserve regional institution names", () => {
  expect(stageLabels).toMatchObject({
    skims_listing: "SKIMS listing",
    hmscl_listing: "HMSCL listing",
    amritsar_listing: "GMC Amritsar listing",
    garhwal_listing: "GMC Srinagar Garhwal listing",
    gmsh_listing: "GMSH Sector 16 listing",
    nerchowk_listing: "SLBSGMCH Nerchowk listing",
  });
});
