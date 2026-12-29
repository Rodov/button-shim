https://shop.pimoroni.com/products/button-shim

Five tactile push buttons and one super-bright RGB LED indicator, ideal
for adding extra input and visual notifications to your Raspberry Pi
alongside most other HATs and pHATs!

This fork
---------

Pimoroni no longer makes the Button SHIM. This version of the library is
for boards that you can build yourself from
https://github.com/kainsamara/button-shim (schematic, Gerber files and
parts list). With a PCA9554/TCA9554 chip they use the I2C address
``0x27``. For a PCA9554A/TCA9554A chip or an original Pimoroni board call
``buttonshim.setup(address=0x3f)`` before anything else.

Installing
----------

.. code:: bash

    curl -fsSL https://raw.githubusercontent.com/Rodov/button-shim/master/install.sh | bash

Other ways to install are described at https://github.com/Rodov/button-shim

Documentation & Support
-----------------------

-  Guides and tutorials - https://learn.pimoroni.com/button-shim
-  Function reference - http://docs.pimoroni.com/buttonshim/
-  GPIO Pinout - https://pinout.xyz/pinout/buttonshim
-  Get help - http://forums.pimoroni.com/c/support

Unofficial / Third-party libraries
----------------------------------

-  Go library by Tom Mitchell - https://github.com/tomnz/button-shim-go
