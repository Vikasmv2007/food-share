import shutil
import os

src_dir = r"C:\Users\admin\.gemini\antigravity-ide\brain\607ee85a-5142-4358-b153-b753a95b724a"
dst_dir = r"c:\Users\admin\OneDrive\Desktop\5day\adk-workspace\food-share\assets"

os.makedirs(dst_dir, exist_ok=True)

banner_src = os.path.join(src_dir, "cover_page_banner_1782231696947.png")
banner_dst = os.path.join(dst_dir, "cover_page_banner.png")
shutil.copy(banner_src, banner_dst)
print("Copied banner")

diag_src = os.path.join(src_dir, "architecture_diagram_1782231681055.png")
diag_dst = os.path.join(dst_dir, "architecture_diagram.png")
shutil.copy(diag_src, diag_dst)
print("Copied diagram")
