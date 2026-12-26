from pythonforandroid.recipe import current_directory
from pythonforandroid.recipes.pygame import Pygame2Recipe as BasePygame2Recipe


class Pygame2Recipe(BasePygame2Recipe):
    def prebuild_arch(self, arch):
        super().prebuild_arch(arch)
        with current_directory(self.get_build_dir(arch.arch)):
            with open("Setup") as setup_file:
                setup = setup_file.read()

            surface_line = (
                "surface src_c/surface.c src_c/alphablit.c "
                "src_c/surface_fill.c $(SDL) $(DEBUG)"
            )
            fixed_surface_line = (
                "surface src_c/simd_blitters_sse2.c "
                "src_c/simd_blitters_avx2.c src_c/surface.c "
                "src_c/alphablit.c src_c/surface_fill.c $(SDL) $(DEBUG)"
            )
            if surface_line not in setup:
                raise RuntimeError(
                    "pygame Android Setup template has no expected surface module"
                )

            with open("Setup", "w") as setup_file:
                setup_file.write(setup.replace(surface_line, fixed_surface_line, 1))


recipe = Pygame2Recipe()
