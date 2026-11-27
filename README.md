> **sandbranch fork, branch `inkscape-1.4`.** Reworked for Inkscape 1.4 so
> the drawing looks exactly the same after the transforms are applied,
> checked by rendering every test drawing before and after with Inkscape and
> comparing the pixels (in mm, px and scaled documents). What it fixes:
>
> * Arcs are kept as arcs. Upstream converted them to curves through inkex's
>   `CubicSuperPath`, which puts the end of an arc in the wrong place when
>   its radii have to be enlarged (any arc drawn by hand that is a little
>   too small).
> * Circles and ellipses under rotation, skew or uneven scale were drawn
>   wrong (an approximate warning was all you got). They now stay circles or
>   ellipses when they can and become exact arc paths when they can not.
> * Rects under uneven scale combined with rotation, or skew, came out the
>   wrong shape and kept a `rotate()` transform; they become paths now.
> * `<line>` elements were not transformed at all; polylines and polygons
>   written as `x y x y` (no commas) were not transformed either.
> * Stroke widths were wrong when inherited from a group under nested scaled
>   groups, and ignored when given as a `stroke-width="3"` attribute
>   instead of in `style` (#63). Dashes and dash offsets were not scaled.
> * `inkscape:label` and other Inkscape attributes of paths were deleted
>   (#63). Only the ones that regenerate a shape (star, spiral, arc and
>   path effect parameters) are removed now.
> * Clones (`<use>`) were drawn with their original's transform twice.
> * Clip paths and masks stayed behind when the object moved (#42), and
>   gradients and patterns were not moved with the object (#6).
> * Objects with a filter keep their transform (a blur can not be baked).
> * Numbers were rounded to 6 significant digits; now 10.
>
> Strokes under uneven scale or skew can not be one stroke width, so they
> are scaled by the square root of the determinant, as Inkscape does, and a
> warning says so.
>
> Text takes the scale and translation into its positions, font sizes,
> spacing and stroke (the idea comes from Mario Voigt's copy in MightyScape,
> done here so it renders the same, multi-line text and position lists
> included). A rotation, flip or skew stays as a transform around the
> text's anchor. Text on a path, flowed text and text with a filter, clip
> or mask keep the whole transform.
>
> Install for development: `dev/install.sh` (symlinks into the user
> extensions folder). Compare renders yourself: `dev/compare.py OUTDIR`.
> Tests: `PYTHONPATH=/usr/share/inkscape/extensions python3 -m pytest`.

# inkscape-applytransforms
An Inkscape extension which recursively applies transformations to shapes.

Note that performing this operation on certain shapes (stars, lpes, ...) will convert them to paths,
and clones are affected in strange ways due to clone transforms behave.

**update 2020-7-27** - updated to work with Inkscape 1.0+. Use legacy branch `inkscape-pre1.0-compat` for prior version of Inkscape.

**update 2016-1-5** - now only affects selected shapes when there is an active selection.

## Installation

Download `applytransform.inx` and `applytransform.py`, then copy them to the Inkscape installation folder subdirectory `share\inkscape\extensions`.
  * On Windows this may be `C:\Program Files\Inkscape\share\inkscape\extensions` (or `%appdata%\inkscape\extensions` if you don't want to install globally)
  * On Ubuntu, this may be `/usr/share/inkscape/extensions/` or (`~/.config/inkscape/extensions` if you don't want to install globally)
  * On macOS, this may be `~/Library/Application Support/org.inkscape.Inkscape/config/inkscape/extensions`
  * Generally, you should be able to go to the Inkscape Preferences, select `System`, and see the path for `User extensions`
  
If the downloaded files have `.txt` suffixes added by GitHub, be sure to remove them. Restart Inkscape if it's running.

### Arch Linux
This package is also available via the [AUR](https://aur.archlinux.org/packages/inkscape-applytransforms-git/).
```bash
pacaur -S inkscape-applytransforms-git
```

## Usage

Activate the extension from the main menu:

> Extensions | Modify Path | Apply Transform

or use it from the command line. The id of the extension is automatically available as an action:

> `inkscape test.svg --actions="com.klowner.filter.apply-transform.noprefs;export-filename:out.svg;export-do"`

or for older versions of Inkscape:

> `inkscape -g --verb com.klowner.filter.apply_transform test.svg`
