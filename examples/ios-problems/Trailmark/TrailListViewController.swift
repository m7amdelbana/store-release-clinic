import UIKit

final class TrailListViewController: UITableViewController {
    private var trails: [String] = []

    override func viewDidLoad() {
        super.viewDidLoad()
        title = "Trails"
        trails = UserDefaults.standard.stringArray(forKey: "savedTrails") ?? []
    }

    override func tableView(_ tableView: UITableView, numberOfRowsInSection section: Int) -> Int {
        trails.count
    }
}
