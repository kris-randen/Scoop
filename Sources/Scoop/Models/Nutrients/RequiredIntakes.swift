//
//  RequiredIntakes.swift
//  messaging
//
//  Created by Krishnaswami Rajendren on 10/25/22.
//

import Foundation
//import Collections
import OrderedCollections

@available(iOS 15.0, *)
public enum Level: CaseIterable, Codable, Equatable {
    case ai
    case ui
    case dv
}

@available(iOS 15.0, *)
public protocol RequireableIntakes {
    var daily: OrderedDictionary<Level, GenderizableIntakes> { get set }
}

@available(iOS 15.0, *)
public protocol GenderizableIntakes {
    var genderIntake: OrderedDictionary<Demography.GenderAndLifeStage, AgeGroupIntakes> { get set }
}

@available(iOS 15.0, *)
public enum NutrientValueType {
    case value
    case scaled
    case nqi
}

@available(iOS 15.0, *)
public protocol AgeGroupableIntakes {
    associatedtype Group: Hashable
    var intakes: OrderedDictionary<Group, NutrientIntakes> { get set }
}

@available(iOS 15.0, *)
public struct AgeGroupIntakes: AgeGroupableIntakes {
    public typealias Group = Demography.AgeGroup
    public var intakes: OrderedDictionary<Demography.AgeGroup, NutrientIntakes>
}

@available(iOS 15.0, *)
public struct GenderIntakes: GenderizableIntakes {
    public var genderIntake: OrderedDictionary<Demography.GenderAndLifeStage, AgeGroupIntakes>
}

@available(iOS 15.0, *)
public struct RequiredIntakes: RequireableIntakes {
    public var daily: OrderedDictionary<Level, GenderizableIntakes>
}

@available(iOS 15.0, *)
public struct Intakes {
    /// DRI tables by life stage, built from the shared, cited reference data
    /// (`/reference-data`, bundled as `Resources/scoop-reference.json`) instead of hand-typed values.
    ///
    /// - `.ai` holds each group's intake target: the RDA where one exists, otherwise the AI.
    ///   (The name is kept for compatibility; the old hand-typed table also mixed RDAs and AIs under `.ai`.)
    /// - `.ui` holds Tolerable Upper Intake Levels (UL) where the source determines one. Some ULs apply
    ///   only to supplements or synthetic forms; see `ReferenceData.Value.basis`.
    /// - Values are in each nutrient's Swift unit (e.g. water in grams, so 3.7 L becomes 3700).
    public static let required: RequiredIntakes = build(from: ReferenceData.shared)

    static let genders: [Demography.GenderAndLifeStage] = [.male, .female, .pregnant, .lactating]
    static let ageGroups: [Demography.AgeGroup] = [.baby, .infant, .toddler, .child, .preteen, .teen, .adult, .middle, .old, .senior]

    static func build(from ref: ReferenceData) -> RequiredIntakes {
        func table(_ valueFor: @escaping (String, String) -> Double?) -> GenderIntakes {
            var byGender = OrderedDictionary<Demography.GenderAndLifeStage, AgeGroupIntakes>()
            for gender in genders {
                var byAge = OrderedDictionary<Demography.AgeGroup, NutrientIntakes>()
                for group in ageGroups {
                    guard let stage = ref.lifeStageId(gender: gender, ageGroup: group) else { continue }
                    byAge[group] = ref.nutrientIntakes { nutrientId in valueFor(nutrientId, stage) }
                }
                byGender[gender] = AgeGroupIntakes(intakes: byAge)
            }
            return GenderIntakes(genderIntake: byGender)
        }
        return RequiredIntakes(daily: [
            .ai: table { ref.target($0, $1)?.value },
            .ui: table { ref.upperLimit($0, $1)?.value },
        ])
    }
}
