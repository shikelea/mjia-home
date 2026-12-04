import QtQuick
import "../../scene"

// The production header reads structured device measurements. Missing data
// stays unknown; outdoor weather is unbound until a weather service exists.
HomeHeader {
    id: header
    homeName: "家"
    outdoorTemperature: "--"
    sunny: false
    temperature: measurements.temperature
    humidity: measurements.humidity
    airQuality: measurements.airQuality

    readonly property var measurements: {
        let temperature = "--"
        let humidity = "--"
        let airQuality = "--"
        const devices = App.devices || []
        for (const device of devices) {
            if (!device.online)
                continue
            const reading = (App.climateMeasurements || {})[device.did] || ({})
            if (temperature === "--" && reading.temperature !== undefined) {
                let value = Number(reading.temperature)
                if (Number.isFinite(value)) {
                    if (Math.abs(value) > 60)
                        value /= 10
                    temperature = value.toFixed(1) + "°C"
                }
            }
            if (humidity === "--") {
                let value = reading["relative-humidity"]
                if (value === undefined)
                    value = reading.humidity
                value = Number(value)
                if (Number.isFinite(value)) {
                    if (value > 100)
                        value /= 10
                    humidity = Math.round(value) + "%"
                }
            }
            const text = String(device.metrics || "")
            const air = text.match(/(?:空气质量|空气|AQI)\s*[:：]?\s*(优|良|轻度污染|中度污染|重度污染)/i)
            if (airQuality === "--" && air)
                airQuality = air[1]
        }
        return { temperature: temperature, humidity: humidity, airQuality: airQuality }
    }
}
