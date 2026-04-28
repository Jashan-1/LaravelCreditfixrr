<?php

use Illuminate\Support\Facades\Route;
use Modules\ImporterApi\Http\Controllers\ImporterApiController;

Route::middleware(['auth:sanctum'])->prefix('v1')->group(function () {
    Route::apiResource('importerapis', ImporterApiController::class)->names('importerapi');
});
