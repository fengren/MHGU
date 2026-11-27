option(MHGU_BASELINE "Build the original upstream BOOT-button example" OFF)
if(MHGU_BASELINE)
  idf_component_register(SRCS "upstream_example.cpp" PRIV_REQUIRES esp_driver_gpio)
else()
  idf_component_register(SRCS "controller.cpp" "protocol.cpp"
                         PRIV_REQUIRES esp_driver_gpio esp_driver_uart esp_timer)
endif()
target_compile_features(${COMPONENT_LIB} PRIVATE cxx_std_23)
