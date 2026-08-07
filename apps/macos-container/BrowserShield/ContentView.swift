import SwiftUI
import SafariServices

struct ContentView: View {
    var body: some View {
        VStack(spacing: 24) {
            Image(systemName: "shield.checkmark.fill")
                .resizable()
                .aspectRatio(contentMode: .fit)
                .frame(width: 64, height: 64)
                .foregroundColor(.cyan)

            Text("Browser Shield")
                .font(.system(size: 24, weight: .bold))

            Text("Web Behavior Correction for Safari & Chrome")
                .font(.system(size: 13, weight: .medium))
                .foregroundColor(.secondary)

            VStack(alignment: .leading, spacing: 12) {
                SetupStepRow(number: "1", title: "Open Safari Extension Preferences", desc: "Enable Browser Shield in Safari -> Preferences -> Extensions.")
                SetupStepRow(number: "2", title: "Allow on All Websites", desc: "Grant permission so Browser Shield can restore selection and block tracking.")
                SetupStepRow(number: "3", title: "Chrome Unpacked Installation", desc: "For Chrome, load dist/chrome into chrome://extensions in Developer mode.")
            }
            .padding()
            .background(Color(NSColor.controlBackgroundColor))
            .cornerRadius(12)

            Button(action: {
                SFSafariApplication.showPreferencesForExtension(withIdentifier: "com.anthony.browser-shield.extension") { _ in }
            }) {
                Text("Open Safari Extension Settings")
                    .font(.system(size: 13, weight: .semibold))
                    .padding(.horizontal, 16)
                    .padding(.vertical, 8)
            }
            .buttonStyle(.borderedProminent)
            .tint(.cyan)
        }
        .padding(32)
        .frame(width: 520, height: 420)
    }
}

struct SetupStepRow: View {
    let number: String
    let title: String
    let desc: String

    var body: some View {
        HStack(alignment: .top, spacing: 12) {
            Text(number)
                .font(.system(size: 12, weight: .bold))
                .frame(width: 24, height: 24)
                .background(Color.cyan.opacity(0.2))
                .foregroundColor(.cyan)
                .clipShape(Circle())

            VStack(alignment: .leading, spacing: 2) {
                Text(title)
                    .font(.system(size: 13, weight: .semibold))
                Text(desc)
                    .font(.system(size: 11))
                    .foregroundColor(.secondary)
            }
        }
    }
}
