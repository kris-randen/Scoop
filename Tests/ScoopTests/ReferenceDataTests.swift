import XCTest
import OrderedCollections
@testable import Scoop

/// Checks that the Swift code reads the shared reference data correctly.
/// (That the data itself matches the official tables is checked by the Python live tests.)
final class ReferenceDataTests: XCTestCase {
    let ref = ReferenceData.shared

    func testBundleLoads() throws {
        XCTAssertEqual(ref.format, "scoop-reference-bundle/0.1")
        XCTAssertGreaterThan(ref.referenceValues.count, 1000)
    }

    func testEveryCatalogSymbolMapsToASwiftCase() {
        let swiftSymbols = Set(
            Nutrient.Macro.allCases.map { ReferenceData.swiftSymbol(for: $0) } +
            Nutrient.Micro.Vitamin.allCases.map { ReferenceData.swiftSymbol(for: $0) } +
            Nutrient.Micro.Mineral.allCases.map { ReferenceData.swiftSymbol(for: $0) })
        for n in ref.nutrients {
            guard let symbol = n.legacySwiftSymbol else { continue }
            XCTAssertTrue(swiftSymbols.contains(symbol), "\(n.id): \(symbol) has no Swift case")
        }
    }

    // MARK: Intakes.required (DRI targets and ULs)

    private func value(_ level: Level, _ gender: Demography.GenderAndLifeStage, _ group: Demography.AgeGroup,
                       _ nutrient: any NutrientType) -> Double? {
        guard let byGender = Intakes.required.daily[level],
              let byAge = byGender.genderIntake[gender]?.intakes[group] else { return nil }
        switch nutrient {
        case let m as Nutrient.Macro: return (byAge.intakes[.macro] as? MacroIntakes)?.intakes[m]
        case let v as Nutrient.Micro.Vitamin: return (byAge.intakes[.vitamin] as? VitaminIntakes)?.intakes[v]
        case let m as Nutrient.Micro.Mineral: return (byAge.intakes[.mineral] as? MineralIntakes)?.intakes[m]
        default: return nil
        }
    }

    func testPublishedTargets() {
        // Spot checks against the National Academies summary tables.
        XCTAssertEqual(value(.ai, .female, .adult, Nutrient.Micro.Mineral.Fe), 18)
        XCTAssertEqual(value(.ai, .male, .adult, Nutrient.Micro.Vitamin.c), 90)
        XCTAssertEqual(value(.ai, .female, .senior, Nutrient.Micro.Vitamin.d), 20)    // was 15 in the old table
        XCTAssertEqual(value(.ai, .male, .baby, Nutrient.Micro.Mineral.Fe), 0.27)     // was 30 in the old table
        XCTAssertEqual(value(.ai, .female, .infant, Nutrient.Micro.Vitamin.c), 50)    // was 40 in the old table
        XCTAssertEqual(value(.ai, .pregnant, .adult, Nutrient.Micro.Mineral.Fe), 27)
        XCTAssertEqual(value(.ai, .lactating, .teen, Nutrient.Micro.Vitamin.a), 1200)
        XCTAssertEqual(value(.ai, .female, .senior, Nutrient.Macro.protein), 46)      // missing in the old table
        XCTAssertEqual(value(.ai, .male, .adult, Nutrient.Macro.water), 3700)          // 3.7 L, in grams
        XCTAssertEqual(value(.ai, .male, .adult, Nutrient.Micro.Mineral.Cl), 2.3)
    }

    func testUpperLimits() {
        XCTAssertEqual(value(.ui, .male, .adult, Nutrient.Micro.Mineral.Zn), 40)
        XCTAssertEqual(value(.ui, .female, .teen, Nutrient.Micro.Vitamin.d), 100)
        XCTAssertEqual(value(.ui, .male, .middle, Nutrient.Micro.Mineral.P), 4000)
        XCTAssertNil(value(.ui, .male, .adult, Nutrient.Micro.Vitamin.k))            // ND in the source
    }

    func testNoGroupIsMissing() {
        for gender in [Demography.GenderAndLifeStage.male, .female] {
            for group in Intakes.ageGroups {
                XCTAssertNotNil(value(.ai, gender, group, Nutrient.Micro.Vitamin.a), "\(gender) \(group)")
            }
        }
        for gender in [Demography.GenderAndLifeStage.pregnant, .lactating] {
            for group in [Demography.AgeGroup.teen, .adult, .middle] {
                XCTAssertNotNil(value(.ai, gender, group, Nutrient.Micro.Mineral.Fe), "\(gender) \(group)")
            }
        }
    }

    // MARK: Profiles.profile (legacy NQI daily values) must not change

    func testLegacyDailyValuesAreUnchanged() {
        let p = Profiles.profile
        let vit = (p.intakes.intakes[.vitamin] as! VitaminIntakes).intakes
        let min = (p.intakes.intakes[.mineral] as! MineralIntakes).intakes
        let mac = (p.intakes.intakes[.macro] as! MacroIntakes).intakes
        // The hand-typed literal this replaced, in its original order.
        let expectedVit: [(Nutrient.Micro.Vitamin, Double)] = [
            (.a, 900), (.c, 90), (.d, 20), (.e, 15), (.k, 120), (.b1, 1.2), (.b2, 1.3),
            (.b3, 16), (.b6, 1.7), (.b9, 400), (.b12, 2.4), (.b5, 5), (.b7, 30), (.b4, 550)]
        let expectedMin: [(Nutrient.Micro.Mineral, Double)] = [
            (.Ca, 1300), (.Cr, 35), (.Cu, 900), (.F, 4), (.I, 150), (.Fe, 18), (.Mg, 420), (.Mn, 2.3),
            (.Mo, 45), (.P, 1250), (.Se, 55), (.Zn, 11), (.K, 4700), (.Na, 2300), (.Cl, 2.3)]
        let expectedMac: [(Nutrient.Macro, Double)] = [
            (.water, 3700), (.carbs, 130), (.sugar, 20), (.fats, 78), (.fiber, 38), (.linoleicAcid, 17),
            (.aLinoleicAcid, 1.6), (.protein, 56), (.energy, Constants.DRI.energy), (.cholesterol, 300),
            (.saturatedFat, 13), (.transFat, 2), (.epa, 0.5), (.dha, 0.5)]
        XCTAssertEqual(Array(vit.keys), expectedVit.map { $0.0 })
        XCTAssertEqual(Array(min.keys), expectedMin.map { $0.0 })
        XCTAssertEqual(Array(mac.keys), expectedMac.map { $0.0 })
        for (k, v) in expectedVit { XCTAssertEqual(vit[k], v, "\(k)") }
        for (k, v) in expectedMin { XCTAssertEqual(min[k], v, "\(k)") }
        for (k, v) in expectedMac { XCTAssertEqual(mac[k], v, "\(k)") }
        XCTAssertEqual(p.description, "Daily Value")
        XCTAssertEqual(p.type, .value)
    }
}
