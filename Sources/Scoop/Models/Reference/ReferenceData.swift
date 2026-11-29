//
//  ReferenceData.swift
//  Scoop
//
//  Loads the shared, cited reference data (nutrients, DRI tables, daily values) from
//  Resources/scoop-reference.json. That file is generated from /reference-data by
//  `python -m scoop_ref bundle`; do not edit it by hand.
//

import Foundation
import OrderedCollections

@available(iOS 15.0, *)
public struct ReferenceData: Decodable {
    public struct NutrientEntry: Decodable {
        public let id: String
        public let name: String
        public let category: String
        public let unit: String
        public let fdcNutrientIds: [Int]
        public let legacySwiftSymbol: String?
        public let legacyNqiRole: String?
    }

    public struct LegacySwiftKey: Decodable {
        public let genderAndLifeStage: String
        public let ageGroup: String
    }

    public struct LifeStage: Decodable {
        public let id: String
        public let label: String
        public let sex: String
        public let physiologicalState: String
        public let ageMonthsMin: Int
        public let ageMonthsMax: Int?
        public let legacySwift: [LegacySwiftKey]
    }

    public struct Value: Decodable {
        public let nutrientId: String
        public let lifeStageId: String
        public let kind: String
        /// nil when the source table says ND (not determinable).
        public let value: Double?
        public let unit: String
        public let basis: String
        public let sourceId: String
        public let status: String
    }

    public struct DailyValue: Decodable {
        public let profileId: String
        public let nutrientId: String
        public let value: Double
        public let unit: String
    }

    public let format: String
    public let schemaVersion: String
    public let nutrients: [NutrientEntry]
    public let lifeStages: [LifeStage]
    public let referenceValues: [Value]
    public let dailyValues: [DailyValue]

    // MARK: Loading

    public static let resourceName = "scoop-reference"

    public static func load(from data: Data) throws -> ReferenceData {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return try decoder.decode(ReferenceData.self, from: data)
    }

    public static func loadBundled() throws -> ReferenceData {
        guard let url = Bundle.module.url(forResource: resourceName, withExtension: "json") else {
            throw CocoaError(.fileNoSuchFile)
        }
        return try load(from: Data(contentsOf: url))
    }

    /// The bundled reference data. Missing or malformed data is a packaging error, so this traps.
    public static let shared: ReferenceData = {
        do { return try loadBundled() } catch {
            fatalError("Scoop reference data (\(resourceName).json) failed to load: \(error)")
        }
    }()

    // MARK: Lookups

    public func value(_ nutrientId: String, _ lifeStageId: String, kind: String) -> Value? {
        referenceValues.first { $0.nutrientId == nutrientId && $0.lifeStageId == lifeStageId && $0.kind == kind }
    }

    /// The intake target for a group: the RDA if one exists, else the AI.
    public func target(_ nutrientId: String, _ lifeStageId: String) -> Value? {
        value(nutrientId, lifeStageId, kind: "RDA") ?? value(nutrientId, lifeStageId, kind: "AI")
    }

    public func upperLimit(_ nutrientId: String, _ lifeStageId: String) -> Value? {
        value(nutrientId, lifeStageId, kind: "UL")
    }

    public func lifeStageId(gender: Demography.GenderAndLifeStage, ageGroup: Demography.AgeGroup) -> String? {
        let g = String(describing: gender), a = String(describing: ageGroup)
        return lifeStages.first { $0.legacySwift.contains { $0.genderAndLifeStage == g && $0.ageGroup == a } }?.id
    }

    public func nutrientId(for nutrient: any NutrientType) -> String? {
        let symbol = ReferenceData.swiftSymbol(for: nutrient)
        return nutrients.first { $0.legacySwiftSymbol == symbol }?.id
    }

    public func catalogUnit(_ nutrientId: String) -> String? {
        nutrients.first { $0.id == nutrientId }?.unit
    }

    public static func swiftSymbol(for nutrient: any NutrientType) -> String {
        switch nutrient {
        case let m as Nutrient.Macro: return "Nutrient.Macro.\(String(describing: m))"
        case let v as Nutrient.Micro.Vitamin: return "Nutrient.Micro.Vitamin.\(String(describing: v))"
        case let m as Nutrient.Micro.Mineral: return "Nutrient.Micro.Mineral.\(String(describing: m))"
        default: return String(describing: nutrient)
        }
    }

    // MARK: Units

    /// Power of ten of a catalog unit relative to grams. Water's "L" is taken as 1 kg.
    static func powerOfTen(catalogUnit: String) -> Int8? {
        switch catalogUnit {
        case "ug": return -6
        case "mg": return -3
        case "g": return 0
        case "L": return 3
        default: return nil
        }
    }

    /// Convert a value from the catalog unit to the unit the Swift nutrient enum declares.
    /// Energy (kcal) is passed through unchanged.
    public static func toSwiftUnit(_ value: Double, catalogUnit: String, nutrient: any NutrientType) -> Double {
        guard let from = powerOfTen(catalogUnit: catalogUnit) else { return value }
        let exponent = Int(from) - Int(nutrient.unit.rawValue)
        if exponent == 0 { return value }
        let scaled = value * pow(10.0, Double(exponent))
        return (scaled * 1e9).rounded() / 1e9  // drop binary noise such as 3.7 * 1000 = 3700.0000000000005
    }

    // MARK: Legacy-shaped views

    private func intakes<Key: NutrientType & Hashable>(
        _ cases: [Key], _ valueFor: (String) -> Double?
    ) -> OrderedDictionary<Key, Double> {
        var out = OrderedDictionary<Key, Double>()
        for c in cases {
            guard let nid = nutrientId(for: c), let unit = catalogUnit(nid), let v = valueFor(nid) else { continue }
            out[c] = ReferenceData.toSwiftUnit(v, catalogUnit: unit, nutrient: c)
        }
        return out
    }

    /// Intakes for one life stage in the legacy Swift shape, from `valueFor(nutrientId)`.
    public func nutrientIntakes(_ valueFor: (String) -> Double?) -> NutrientIntakes {
        NutrientIntakes(intakes: [
            .vitamin: VitaminIntakes(intakes: intakes(Nutrient.Micro.Vitamin.allCases, valueFor)),
            .mineral: MineralIntakes(intakes: intakes(Nutrient.Micro.Mineral.allCases, valueFor)),
            .macro: MacroIntakes(intakes: intakes(Nutrient.Macro.allCases, valueFor)),
        ])
    }

    /// A daily-value profile (e.g. "scoop_legacy_v0") as a legacy `NutrientProfile`, in file order.
    public func dailyValueProfile(_ profileId: String, description: String = "Daily Value") -> NutrientProfile {
        let rows = dailyValues.filter { $0.profileId == profileId }
        var vit = OrderedDictionary<Nutrient.Micro.Vitamin, Double>()
        var mins = OrderedDictionary<Nutrient.Micro.Mineral, Double>()
        var mac = OrderedDictionary<Nutrient.Macro, Double>()
        for row in rows {
            guard let symbol = nutrients.first(where: { $0.id == row.nutrientId })?.legacySwiftSymbol else { continue }
            if let v = Nutrient.Micro.Vitamin.allCases.first(where: { ReferenceData.swiftSymbol(for: $0) == symbol }) {
                vit[v] = ReferenceData.toSwiftUnit(row.value, catalogUnit: row.unit, nutrient: v)
            } else if let m = Nutrient.Micro.Mineral.allCases.first(where: { ReferenceData.swiftSymbol(for: $0) == symbol }) {
                mins[m] = ReferenceData.toSwiftUnit(row.value, catalogUnit: row.unit, nutrient: m)
            } else if let m = Nutrient.Macro.allCases.first(where: { ReferenceData.swiftSymbol(for: $0) == symbol }) {
                mac[m] = ReferenceData.toSwiftUnit(row.value, catalogUnit: row.unit, nutrient: m)
            }
        }
        return NutrientProfile(
            intakes: NutrientIntakes(intakes: [
                .vitamin: VitaminIntakes(intakes: vit),
                .mineral: MineralIntakes(intakes: mins),
                .macro: MacroIntakes(intakes: mac),
            ]),
            description: description,
            type: .value)
    }
}
