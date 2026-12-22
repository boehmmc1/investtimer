# Baut das Homescreen-Widget (WidgetKit) und den eigenen Bridge-ViewController in das Xcode-Projekt ein.
# Ohne Mac nicht von Hand editierbar, daher per xcodeproj-Gem (kommt mit CocoaPods/fastlane). Mehrfach ausfuehrbar.
#   cd app/ios && gem install xcodeproj --no-document && ruby widget_einbauen.rb
require 'xcodeproj'

PFAD = File.join(__dir__, 'App', 'App.xcodeproj')
proj = Xcodeproj::Project.open(PFAD)
app = proj.targets.find { |t| t.name == 'App' } or abort 'Target App fehlt'

# 1) AppViewController.swift (registriert WidgetBruecke) in das App-Target
app_gruppe = proj.main_group.find_subpath('App', false) or abort 'Gruppe App fehlt'
unless app.source_build_phase.files_references.compact.any? { |f| f.path&.end_with?('AppViewController.swift') }
  ref = app_gruppe.files.find { |f| f.path == 'AppViewController.swift' } || app_gruppe.new_reference('AppViewController.swift')
  app.add_file_references([ref])
end
# WidgetKit/SwiftUI/Foundation werden ueber 'import' automatisch gelinkt (Swift-Autolinking); keine festen SDK-Pfade im Projekt.

# 2) Widget-Erweiterung
widget = proj.targets.find { |t| t.name == 'InvestTimerWidget' }
unless widget
  widget = proj.new_target(:app_extension, 'InvestTimerWidget', :ios, '15.0', nil, :swift)
  gruppe = proj.main_group.find_subpath('InvestTimerWidget', true)
  gruppe.set_source_tree('<group>')
  gruppe.set_path('InvestTimerWidget')
  swift = gruppe.new_reference('InvestTimerWidget.swift')
  gruppe.new_reference('Info.plist')
  gruppe.new_reference('InvestTimerWidget.entitlements')
  widget.add_file_references([swift])
  widget.frameworks_build_phase.files.to_a.each(&:remove_from_project)   # new_target legt Foundation mit festem SDK-Pfad an
  proj.frameworks_group.recursive_children.select { |f| f.respond_to?(:path) && f.path.to_s.include?('Platforms/iPhoneOS.platform') }.each(&:remove_from_project)
  app_cfg = app.build_configurations.first.build_settings
  widget.build_configurations.each do |c|
    s = c.build_settings
    s['PRODUCT_BUNDLE_IDENTIFIER'] = 'net.investtimer.app.widget'
    s['INFOPLIST_FILE'] = 'InvestTimerWidget/Info.plist'
    s['CODE_SIGN_ENTITLEMENTS'] = 'InvestTimerWidget/InvestTimerWidget.entitlements'
    s['PRODUCT_NAME'] = '$(TARGET_NAME)'
    s['SWIFT_VERSION'] = '5.0'
    s['TARGETED_DEVICE_FAMILY'] = '1'
    s['IPHONEOS_DEPLOYMENT_TARGET'] = '15.0'
    s['MARKETING_VERSION'] = app_cfg['MARKETING_VERSION'] || '1.0'
    s['CURRENT_PROJECT_VERSION'] = app_cfg['CURRENT_PROJECT_VERSION'] || '1'
    s['SKIP_INSTALL'] = 'YES'
    s['GENERATE_INFOPLIST_FILE'] = 'NO'
    s['APPLICATION_EXTENSION_API_ONLY'] = 'YES'
    s['LD_RUNPATH_SEARCH_PATHS'] = ['$(inherited)', '@executable_path/Frameworks', '@executable_path/../../Frameworks']
    s['CODE_SIGN_STYLE'] = app.build_configurations.first.build_settings['CODE_SIGN_STYLE'] || 'Automatic'
    s['DEVELOPMENT_TEAM'] = app_cfg['DEVELOPMENT_TEAM'] if app_cfg['DEVELOPMENT_TEAM']
  end
  app.add_dependency(widget)
  einbetten = app.copy_files_build_phases.find { |p| p.name == 'Embed Foundation Extensions' } ||
              app.new_copy_files_build_phase('Embed Foundation Extensions')
  einbetten.symbol_dst_subfolder_spec = :plug_ins
  bf = einbetten.add_file_reference(widget.product_reference, true)
  bf.settings = { 'ATTRIBUTES' => ['RemoveHeadersOnCopy'] }
end

# Datenschutz-Manifest auch in das Widget-Paket (nutzt UserDefaults der App Group, Grund 1C8F.1)
unless widget.resources_build_phase.files_references.compact.any? { |f| f.path&.end_with?('PrivacyInfo.xcprivacy') }
  gruppe = proj.main_group.find_subpath('InvestTimerWidget', false) or abort 'Gruppe InvestTimerWidget fehlt'
  ref = gruppe.files.find { |f| f.path == 'PrivacyInfo.xcprivacy' } || gruppe.new_reference('PrivacyInfo.xcprivacy')
  widget.add_resources([ref])
end

# 3) Versionsnummern der Erweiterung immer gleich der App (App Store verlangt das)
app_cfg = app.build_configurations.first.build_settings
widget.build_configurations.each do |c|
  c.build_settings['MARKETING_VERSION'] = app_cfg['MARKETING_VERSION'] || '1.0'
  c.build_settings['CURRENT_PROJECT_VERSION'] = app_cfg['CURRENT_PROJECT_VERSION'] || '1'
end
proj.save
puts "Widget und AppViewController im Projekt (Targets: #{proj.targets.map(&:name).join(', ')})"
