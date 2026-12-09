import SwiftUI

@main
struct DeviceProbeApp: App {
    @State private var count = 0

    var body: some Scene {
        WindowGroup {
            VStack {
                Text(String(count))
                    .accessibilityIdentifier("counter")
                    .accessibilityValue(String(count))
                Button("Increment") { count += 1 }
                    .accessibilityIdentifier("increment")
            }
        }
    }
}
