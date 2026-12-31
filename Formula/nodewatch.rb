class Nodewatch < Formula
  desc "LAN dashboard for Bitcoin, Ethereum, internet, hotspot, and GitHub"
  homepage "https://github.com/m-fin/nodewatch"
  url "https://github.com/m-fin/nodewatch/archive/refs/tags/v1.0.0.tar.gz"
  # Fill in after the v1.0.0 tag is published: shasum -a 256 v1.0.0.tar.gz
  sha256 "REPLACE_WITH_RELEASE_SHA256"
  license "MIT"
  head "https://github.com/m-fin/nodewatch.git", branch: "main"

  depends_on "python@3.13"

  def install
    libexec.install "nodewatch", "nw"
    bin.write_exec_script libexec/"nodewatch"
  end

  test do
    assert_match "NodeWatch", shell_output("#{bin}/nodewatch --version")
  end
end
