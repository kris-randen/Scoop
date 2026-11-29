import XCTest
@testable import Scoop

/// Live checks against USDA FoodData Central: fetch real food records and confirm that Scoop's parser
/// produces exactly the amounts USDA publishes (after unit conversion to Scoop's units).
///
/// Needs network. Uses the FDC_API_KEY environment variable (in CI: the FDC_API_KEY repository secret,
/// passed as TEST_RUNNER_FDC_API_KEY), falling back to USDA's rate-limited DEMO_KEY.
final class FDCLiveTests: XCTestCase {
    static let foods = [
        "Carrots, raw",
        "Arugula, raw",
        "Sugars, granulated",
        "Spinach, raw",
        "Egg, whole, raw, fresh",
        "Nuts, almonds",
    ]

    var apiKey: String {
        let k = ProcessInfo.processInfo.environment["FDC_API_KEY"] ?? ""
        return k.isEmpty ? "DEMO_KEY" : k
    }

    /// Power of ten of FDC's unit names relative to grams.
    static let fdcPower: [String: Int] = ["G": 0, "MG": -3, "UG": -6]

    func fetch(_ query: String) async throws -> (data: Data, raw: [String: Any]) {
        var c = URLComponents(string: "https://api.nal.usda.gov/fdc/v1/foods/search")!
        c.queryItems = [
            URLQueryItem(name: "query", value: query),
            URLQueryItem(name: "dataType", value: "SR Legacy"),
            URLQueryItem(name: "pageSize", value: "10"),
            URLQueryItem(name: "api_key", value: apiKey),
        ]
        let (data, response) = try await URLSession.shared.data(from: c.url!)
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        XCTAssertEqual(status, 200, "FDC returned HTTP \(status) for \(query)")
        let json = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
        let foods = try XCTUnwrap(json["foods"] as? [[String: Any]])
        let raw = try XCTUnwrap(foods.first { ($0["description"] as? String) == query }, "no exact match for \(query)")
        return (data, raw)
    }

    func parsedValue(_ intakes: NutrientIntakes, _ n: any NutrientType) -> Double? {
        switch n {
        case let m as Nutrient.Macro: return (intakes.intakes[.macro] as? MacroIntakes)?.intakes[m]
        case let v as Nutrient.Micro.Vitamin: return (intakes.intakes[.vitamin] as? VitaminIntakes)?.intakes[v]
        case let m as Nutrient.Micro.Mineral: return (intakes.intakes[.mineral] as? MineralIntakes)?.intakes[m]
        default: return nil
        }
    }

    func testParserMatchesUSDA() async throws {
        for query in Self.foods {
            let (data, raw) = try await fetch(query)
            let foods = try XCTUnwrap(FoodNutrientParser.parseFoods(from: data), "parser failed on \(query)")
            let food = try XCTUnwrap(foods.first { $0.description == query })
            let parsed: NutrientIntakes = FoodNutrientParser.extract(from: food)
            let rawNutrients = try XCTUnwrap(raw["foodNutrients"] as? [[String: Any]])
            var checked = 0
            for rn in rawNutrients {
                guard let id = rn["nutrientId"] as? Int, let unit = rn["unitName"] as? String,
                      let value = (rn["value"] as? NSNumber)?.doubleValue else { continue }
                if id == Constants.Nutrients.FDCid.energy {
                    XCTAssertEqual(food.energy.value, value, accuracy: 1e-9, "\(query): energy (kcal)")
                    checked += 1
                    continue
                }
                guard let nutrient = Nutrient.fdcMap[id], let p = Self.fdcPower[unit] else { continue }
                let expected = value * pow(10.0, Double(p - Int(nutrient.unit.rawValue)))
                let got = try XCTUnwrap(parsedValue(parsed, nutrient), "\(query): \(nutrient.name) not parsed")
                XCTAssertEqual(got, expected, accuracy: max(1e-9, abs(expected) * 1e-9),
                               "\(query): \(nutrient.name) (FDC \(id), \(value) \(unit))")
                checked += 1
            }
            XCTAssertGreaterThan(checked, 15, "\(query): too few nutrients compared")
        }
    }
}
